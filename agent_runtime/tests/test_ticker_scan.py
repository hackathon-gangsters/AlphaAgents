"""Tests for the watchlist price-scan cron (``_scan_all``).

``get_market_snapshot`` is stubbed (no Yahoo call) and ``inngest_client.send``
is stubbed (no Inngest server).  Watchlist state lives in a fake Redis bound to
``deps.trace_redis``; created jobs land in the module-level memory ``backend``.
"""

from __future__ import annotations

import time

import fakeredis
import pytest

import agent_runtime.inngest_function.ticker_scan as scan
from agent_runtime.api import deps
from agent_runtime.api.deps import backend
from agent_runtime.constants import WATCHLIST_KEY
from agent_runtime.models import JobRecord, JobSpec, JobStatus, WorkflowKind
from agent_runtime.watchlist_models import WatchEntry


@pytest.fixture
def sent(monkeypatch):
    """Stub the Inngest send and a fresh fake Redis; capture submit events."""
    events: list = []

    async def fake_send(event, *args, **kwargs):
        events.append(event)
        return ["evt-id"]

    monkeypatch.setattr(scan.inngest_client, "send", fake_send)
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    return events


def _stub_close(monkeypatch, close: float, status: str = "ok") -> None:
    def fake_snapshot(symbol: str) -> dict:
        if status != "ok":
            return {"status": "error", "error": {"code": "market_data_unavailable"}}
        return {"status": "ok", "symbol": symbol, "snapshot": {"close": close}}

    monkeypatch.setattr(scan, "get_market_snapshot", fake_snapshot)


async def _seed(**kwargs) -> WatchEntry:
    entry = WatchEntry(symbol="AAPL", threshold_pct=5, reference_price=100.0, **kwargs)
    await deps.watchlist_store().put(entry)
    return entry


async def test_fires_analyst_job_over_threshold(monkeypatch, sent):
    _stub_close(monkeypatch, close=105.0)  # +5% vs 100 baseline
    await _seed()

    result = await scan._scan_all()

    assert result["fired"] == ["AAPL"]
    assert len(sent) == 1
    # The fired job is an ANALYST job created in the store, and the ticker is
    # re-baselined to the fired close with trigger bookkeeping updated.
    updated = await deps.watchlist_store().get("AAPL")
    assert updated.reference_price == 105.0
    assert updated.last_job_id is not None
    assert updated.last_triggered_at is not None
    job = await backend.store.get(updated.last_job_id)
    assert job.spec.workflow_kind is WorkflowKind.ANALYST
    assert job.status is JobStatus.QUEUED


async def test_no_fire_under_threshold(monkeypatch, sent):
    _stub_close(monkeypatch, close=104.0)  # +4% < 5%
    await _seed()

    result = await scan._scan_all()

    assert result["fired"] == []
    assert len(sent) == 0
    # Still records the observation for the dashboard.
    updated = await deps.watchlist_store().get("AAPL")
    assert updated.last_close == 104.0
    assert updated.last_change_pct == pytest.approx(4.0)
    assert updated.last_triggered_at is None


async def test_no_fire_during_cooldown(monkeypatch, sent):
    _stub_close(monkeypatch, close=110.0)  # +10% would fire, but in cooldown
    await _seed(last_triggered_at=time.time())

    result = await scan._scan_all()

    assert result["fired"] == []
    assert len(sent) == 0


async def test_no_fire_when_job_in_flight(monkeypatch, sent):
    _stub_close(monkeypatch, close=110.0)  # +10% would fire, but a job is running
    running = JobRecord(
        spec=JobSpec(
            session_id="watchlist:AAPL", message="x", workflow_kind=WorkflowKind.ANALYST
        ),
        status=JobStatus.RUNNING,
    )
    await backend.store.create(running)
    await _seed(last_job_id=running.job_id)

    result = await scan._scan_all()

    assert result["fired"] == []
    assert len(sent) == 0


async def test_skips_ticker_without_snapshot(monkeypatch, sent):
    _stub_close(monkeypatch, close=0.0, status="error")
    await _seed()

    result = await scan._scan_all()

    assert result["fired"] == []
    assert len(sent) == 0


async def test_scan_normalizes_legacy_threshold_and_persists_it(monkeypatch, sent):
    _stub_close(monkeypatch, close=104.0)
    legacy = WatchEntry(symbol="AAPL", threshold_pct=3, reference_price=100.0)
    await deps.trace_redis.hset(WATCHLIST_KEY, legacy.symbol, legacy.model_dump_json())

    result = await scan._scan_all()

    assert result["fired"] == []
    updated = await deps.watchlist_store().get("AAPL")
    assert updated.threshold_pct == 5.0
    raw = await deps.trace_redis.hget(WATCHLIST_KEY, "AAPL")
    assert WatchEntry.model_validate_json(raw).threshold_pct == 5.0


async def test_cooldown_helper_window():
    now = 1_000_000.0
    fresh = WatchEntry(symbol="AAPL", threshold_pct=5, last_triggered_at=now - 60)
    stale = WatchEntry(
        symbol="AAPL", threshold_pct=5, last_triggered_at=now - (7 * 3600)
    )
    assert scan._in_cooldown(fresh, now=now) is True
    assert scan._in_cooldown(stale, now=now) is False
    assert (
        scan._in_cooldown(WatchEntry(symbol="AAPL", threshold_pct=5), now=now) is False
    )
