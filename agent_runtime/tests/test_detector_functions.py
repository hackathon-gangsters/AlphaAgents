"""Tests for the Inngest scan functions' gating and publication.

The scan bodies are covered in ``test_detector_scans.py``; what matters here is
the operator-facing behavior layered on top: the runtime on/off switch, routing
an on-demand request to the right scan, and publishing detections as
``market/event.detected`` events keyed for idempotency.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace

import fakeredis
import pytest

from agent_runtime.api import deps
from agent_runtime.constants import (
    EVENT_DETECTOR_SCAN_REQUESTED,
    EVENT_MARKET_DETECTED,
    SCAN_EARNINGS,
    SCAN_PRICE_VOLUME,
)
from agent_runtime.detector import functions as fx
from agent_runtime.detector.models import DetectedEvent, EventKind, ScanSummary
from agent_runtime.models import WorkflowKind


class FakeStep:
    """Just enough of the Inngest step API to drive ``_execute``."""

    def __init__(self) -> None:
        self.sent: list = []

    async def run(self, step_id: str, handler, *args):
        return await handler(*args)

    async def send_event(self, step_id: str, events):
        self.sent.extend(events)
        return ["evt"]


def _ctx(*, event_name: str | None = None, data: dict | None = None) -> SimpleNamespace:
    """A cron firing has no scan-request event; a manual one does."""
    event = (
        SimpleNamespace(name=event_name, data=data or {})
        if event_name is not None
        # Inngest delivers cron runs as its own scheduled-timer event.
        else SimpleNamespace(name="inngest/scheduled.timer", data={})
    )
    return SimpleNamespace(event=event, step=FakeStep())


@pytest.fixture(autouse=True)
def _fake_redis(monkeypatch):
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())


@pytest.fixture
def _detection(monkeypatch):
    """Make the price/volume scan return one detection without touching a provider."""
    event = DetectedEvent(
        event_id="price_move:AAPL:2026-08-28",
        kind=EventKind.PRICE_MOVE,
        symbol="AAPL",
        observed_at=datetime(2026, 8, 28, tzinfo=UTC),
        event_date=date(2026, 8, 28),
        severity=0.6,
        headline="AAPL fell 10%.",
        data={"return_pct": -10.0},
        source="test",
    )

    async def fake_scan(state, **kwargs):
        return ScanSummary(
            scan=SCAN_PRICE_VOLUME,
            status="completed",
            symbols_checked=1,
            detected=1,
            emitted=1,
            events=[event],
        )

    monkeypatch.setitem(fx.SCAN_RUNNERS, SCAN_PRICE_VOLUME, fake_scan)
    return event


async def test_a_scheduled_scan_does_nothing_while_stopped():
    """Stopped means the cron still fires but the scan returns immediately."""
    await deps.detector_state().set_enabled(False)
    ctx = _ctx()
    result = await fx._execute(ctx, SCAN_PRICE_VOLUME)
    assert result["status"] == "disabled"
    assert ctx.step.sent == []


async def test_a_scheduled_scan_runs_once_started(_detection):
    await deps.detector_state().set_enabled(True)
    result = await fx._execute(_ctx(), SCAN_PRICE_VOLUME)
    assert result["status"] == "completed"
    assert result["detected"] == 1


async def test_a_manual_scan_is_ignored_by_the_other_scan_functions():
    """Every scan function sees every request event and must filter itself out."""
    ctx = _ctx(event_name=EVENT_DETECTOR_SCAN_REQUESTED, data={"scan": SCAN_EARNINGS})
    result = await fx._execute(ctx, SCAN_PRICE_VOLUME)
    assert result["status"] == "not_requested"


async def test_a_manual_scan_named_all_reaches_every_scan(_detection):
    await deps.detector_state().set_enabled(True)
    ctx = _ctx(event_name=EVENT_DETECTOR_SCAN_REQUESTED, data={"scan": "all"})
    result = await fx._execute(ctx, SCAN_PRICE_VOLUME)
    assert result["status"] == "completed"


async def test_a_manual_scan_respects_the_switch_unless_forced(_detection):
    await deps.detector_state().set_enabled(False)

    unforced = _ctx(
        event_name=EVENT_DETECTOR_SCAN_REQUESTED,
        data={"scan": SCAN_PRICE_VOLUME, "force": False},
    )
    assert (await fx._execute(unforced, SCAN_PRICE_VOLUME))["status"] == "disabled"

    forced = _ctx(
        event_name=EVENT_DETECTOR_SCAN_REQUESTED,
        data={"scan": SCAN_PRICE_VOLUME, "force": True},
    )
    assert (await fx._execute(forced, SCAN_PRICE_VOLUME))["status"] == "completed"


async def test_detections_are_published_with_the_event_id_for_idempotency(_detection):
    """Inngest deduplicates sends by id, so the derived event_id is a free layer."""
    await deps.detector_state().set_enabled(True)
    ctx = _ctx()
    await fx._execute(ctx, SCAN_PRICE_VOLUME)

    assert len(ctx.step.sent) == 1
    sent = ctx.step.sent[0]
    assert sent.name == EVENT_MARKET_DETECTED
    assert sent.id == _detection.event_id
    assert sent.data["symbol"] == "AAPL"
    assert sent.data["kind"] == "price_move"


async def test_a_scan_with_no_detections_publishes_nothing(monkeypatch):
    await deps.detector_state().set_enabled(True)

    async def quiet_scan(state, **kwargs):
        return ScanSummary(scan=SCAN_PRICE_VOLUME, status="completed", symbols_checked=7)

    monkeypatch.setitem(fx.SCAN_RUNNERS, SCAN_PRICE_VOLUME, quiet_scan)
    ctx = _ctx()
    result = await fx._execute(ctx, SCAN_PRICE_VOLUME)
    assert result["symbols_checked"] == 7
    assert result["detected"] == 0
    assert ctx.step.sent == []


# --- routing ----------------------------------------------------------------


def _detected(symbol: str = "NVDA", severity: float = 0.6, day: str = "2026-08-28") -> dict:
    return DetectedEvent(
        event_id=f"price_move:{symbol}:{day}",
        kind=EventKind.PRICE_MOVE,
        symbol=symbol,
        observed_at=datetime.fromisoformat(f"{day}T21:30:00+00:00"),
        event_date=date.fromisoformat(day),
        severity=severity,
        headline=f"{symbol} fell 10%.",
        data={"return_pct": -10.0},
        source="test",
    ).model_dump(mode="json")


@pytest.fixture
def _submitted(monkeypatch):
    """Capture submitted specs instead of touching the store or Inngest."""
    specs: list = []

    async def fake_submit(spec, *, source="api"):
        specs.append(spec)
        return SimpleNamespace(job_id=f"job-{len(specs)}")

    monkeypatch.setattr(fx, "submit_spec", fake_submit)
    return specs


async def test_routing_is_off_until_started(_submitted):
    """Detection can run for weeks before anything is allowed to cost money."""
    ctx = _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected())
    result = await fx._route(ctx)
    assert result["status"] == "routing_disabled"
    assert _submitted == []


async def test_a_detection_starts_a_full_flow_job_once_routing_is_on(_submitted):
    await deps.detector_state().set_routing_enabled(True)
    ctx = _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected())

    result = await fx._route(ctx)

    assert result["status"] == "submitted"
    assert result["job_id"] == "job-1"
    assert len(_submitted) == 1
    spec = _submitted[0]
    assert spec.workflow_kind is WorkflowKind.FULL
    assert "NVDA fell 10%." in spec.message
    assert spec.params["trigger"]["event_id"] == "price_move:NVDA:2026-08-28"


async def test_a_second_event_for_the_same_symbol_and_day_is_coalesced(_submitted):
    """A price move and a volume spike on one session are one market event."""
    await deps.detector_state().set_routing_enabled(True)

    first = await fx._route(
        _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected())
    )
    second_event = _detected()
    second_event["event_id"] = "volume_spike:NVDA:2026-08-28"
    second = await fx._route(
        _ctx(event_name=EVENT_MARKET_DETECTED, data=second_event)
    )

    assert first["status"] == "submitted"
    assert second["status"] == "capped"
    assert "already routed" in second["reason"]
    assert len(_submitted) == 1


async def test_the_daily_cap_stops_a_market_wide_day(_submitted, monkeypatch):
    monkeypatch.setenv("ROUTER_MAX_JOBS_PER_DAY", "2")
    await deps.detector_state().set_routing_enabled(True)

    statuses = [
        (
            await fx._route(
                _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected(symbol=sym))
            )
        )["status"]
        for sym in ("AAPL", "NVDA", "MSFT", "TSLA")
    ]

    assert statuses == ["submitted", "submitted", "capped", "capped"]
    assert len(_submitted) == 2


async def test_a_low_severity_event_can_be_filtered_out(_submitted, monkeypatch):
    monkeypatch.setenv("ROUTER_MIN_SEVERITY", "0.5")
    await deps.detector_state().set_routing_enabled(True)

    result = await fx._route(
        _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected(severity=0.2))
    )
    assert result["status"] == "below_severity"
    assert _submitted == []


async def test_a_malformed_event_is_recorded_rather_than_retried(_submitted):
    await deps.detector_state().set_routing_enabled(True)
    result = await fx._route(
        _ctx(event_name=EVENT_MARKET_DETECTED, data={"event_id": "junk"})
    )
    assert result["status"] == "invalid_event"
    assert _submitted == []


async def test_every_decision_is_recorded_including_skips(_submitted):
    """A skip must be visible, or a capped day looks like a broken detector."""
    await deps.detector_state().set_routing_enabled(True)
    await fx._route(_ctx(event_name=EVENT_MARKET_DETECTED, data=_detected()))
    await deps.detector_state().set_routing_enabled(False)
    await fx._route(
        _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected(symbol="AAPL"))
    )

    decisions = await deps.detector_state().recent_routings()
    assert [d.status for d in decisions] == ["routing_disabled", "submitted"]


async def test_detection_and_routing_switch_independently(_submitted):
    """Detection stays on while routing is off — the whole point of two switches."""
    state = deps.detector_state()
    await state.set_enabled(True)
    await state.set_routing_enabled(False)
    assert await state.is_enabled() is True
    assert await state.is_routing_enabled() is False


async def test_the_daily_cap_counts_todays_spending_not_the_event_session(_submitted):
    """An event for an older session still costs today's budget.

    The two counters key on different days on purpose: coalescing is per market
    session, but the cap is about what is spent today. Keying both on the
    session would let backdated events spread across buckets and never trip it,
    and would leave `jobs_today` reading zero after a real submission.
    """
    await deps.detector_state().set_routing_enabled(True)
    today = date.today().isoformat()

    result = await fx._route(
        _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected(day="2026-08-28"))
    )
    assert result["status"] == "submitted"

    counts = await deps.detector_state().routing_counts(today)
    assert counts["jobs_today"] == 1


async def test_coalescing_still_keys_on_the_market_session(_submitted):
    """Same symbol, different sessions: two campaigns, not one."""
    await deps.detector_state().set_routing_enabled(True)

    first = await fx._route(
        _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected(day="2026-08-27"))
    )
    second = await fx._route(
        _ctx(event_name=EVENT_MARKET_DETECTED, data=_detected(day="2026-08-28"))
    )
    assert [first["status"], second["status"]] == ["submitted", "submitted"]
    assert len(_submitted) == 2
