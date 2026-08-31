"""Tests for the watchlist API (GET/POST/DELETE /watchlist).

Uses FastAPI's TestClient with a fake Redis bound to ``deps.trace_redis`` and a
stubbed ``get_market_snapshot`` so no network/Yahoo call is made.
"""

from __future__ import annotations

import fakeredis
from fastapi.testclient import TestClient

import agent_runtime.api.watchlist.routes as watchlist_routes
from agent_runtime.api import deps
from agent_runtime.api.app import app
from agent_runtime.constants import WATCHLIST_KEY
from agent_runtime.watchlist_models import WatchEntry

client = TestClient(app)


def _stub_snapshot(
    monkeypatch, close: float | None = 100.0, status: str = "ok"
) -> None:
    def fake_snapshot(symbol: str) -> dict:
        if status != "ok":
            return {"status": "error", "error": {"code": "market_data_unavailable"}}
        return {"status": "ok", "symbol": symbol, "snapshot": {"close": close}}

    monkeypatch.setattr(watchlist_routes, "get_market_snapshot", fake_snapshot)


def test_add_lists_and_seeds_reference_price(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_snapshot(monkeypatch, close=187.5)

    post = client.post("/watchlist", json={"symbol": "aapl", "threshold_pct": 8})
    assert post.status_code == 201
    body = post.json()
    assert body["symbol"] == "AAPL"  # normalised upper-case
    assert body["threshold_pct"] == 5
    assert body["reference_price"] == 187.5
    assert body["last_close"] == 187.5

    listed = client.get("/watchlist")
    assert listed.status_code == 200
    assert [e["symbol"] for e in listed.json()] == ["AAPL"]


def test_add_uses_fixed_5pct_threshold_when_omitted(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_snapshot(monkeypatch)

    post = client.post("/watchlist", json={"symbol": "NVDA"})  # no threshold_pct
    assert post.status_code == 201
    assert post.json()["threshold_pct"] == 5.0


def test_add_without_snapshot_leaves_reference_none(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_snapshot(monkeypatch, status="error")

    post = client.post("/watchlist", json={"symbol": "MSFT", "threshold_pct": 3})
    assert post.status_code == 201
    assert post.json()["reference_price"] is None


def test_add_ignores_non_positive_compatibility_threshold(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_snapshot(monkeypatch)

    resp = client.post("/watchlist", json={"symbol": "AAPL", "threshold_pct": 0})
    assert resp.status_code == 201
    assert resp.json()["threshold_pct"] == 5.0


async def test_list_normalizes_legacy_threshold(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_snapshot(monkeypatch)
    legacy = WatchEntry(symbol="AAPL", threshold_pct=3)
    await deps.trace_redis.hset(WATCHLIST_KEY, legacy.symbol, legacy.model_dump_json())

    listed = client.get("/watchlist")

    assert listed.status_code == 200
    assert listed.json()[0]["threshold_pct"] == 5.0


def test_delete_roundtrip(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_snapshot(monkeypatch)

    client.post("/watchlist", json={"symbol": "TSLA", "threshold_pct": 8})
    assert client.delete("/watchlist/tsla").status_code == 204
    assert client.get("/watchlist").json() == []


def test_delete_unknown_returns_404(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    assert client.delete("/watchlist/NOPE").status_code == 404


def _stub_send(monkeypatch) -> list:
    """Stub the Inngest send so the run endpoint fires no real event."""
    events: list = []

    async def fake_send(event, *args, **kwargs):
        events.append(event)
        return ["evt-id"]

    monkeypatch.setattr(watchlist_routes.inngest_client, "send", fake_send)
    return events


def test_run_creates_analyst_job_and_links_it(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_snapshot(monkeypatch, close=150.0)
    events = _stub_send(monkeypatch)

    client.post("/watchlist", json={"symbol": "AAPL", "threshold_pct": 5})
    run = client.post("/watchlist/aapl/run")

    assert run.status_code == 201
    body = run.json()
    assert body["last_job_id"] is not None
    # The manual run must NOT disturb the automatic-trigger state.
    assert body["reference_price"] == 150.0
    assert body["last_triggered_at"] is None
    assert len(events) == 1


def test_run_while_in_flight_returns_409(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_snapshot(monkeypatch)
    _stub_send(monkeypatch)

    client.post("/watchlist", json={"symbol": "AAPL", "threshold_pct": 5})
    first = client.post("/watchlist/AAPL/run")
    assert first.status_code == 201
    # The first job is still QUEUED, so a second run is rejected.
    second = client.post("/watchlist/AAPL/run")
    assert second.status_code == 409


def test_run_unknown_symbol_returns_404(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())
    _stub_send(monkeypatch)
    assert client.post("/watchlist/NOPE/run").status_code == 404
