"""Tests for the detector state store (fakeredis)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import fakeredis
import pytest

from agent_runtime.detector.models import DetectedEvent, EventKind
from agent_runtime.detector.state import DetectorState


@pytest.fixture
def state() -> DetectorState:
    return DetectorState(fakeredis.FakeAsyncRedis())


def _event(event_id: str = "price_move:AAPL:2026-08-28") -> DetectedEvent:
    return DetectedEvent(
        event_id=event_id,
        kind=EventKind.PRICE_MOVE,
        symbol="AAPL",
        observed_at=datetime(2026, 8, 28, tzinfo=UTC),
        event_date=date(2026, 8, 28),
        severity=0.6,
        headline="AAPL fell 10% ...",
        data={"return_pct": -10.0},
        source="test",
    )


async def test_enabled_falls_back_to_the_boot_default(state, monkeypatch):
    """An unset key means no operator has decided yet."""
    monkeypatch.setattr("agent_runtime.detector.state.DETECTOR_ENABLED_DEFAULT", True)
    assert await state.is_enabled() is True


async def test_explicit_switch_overrides_the_boot_default(state, monkeypatch):
    """Once set, the runtime flag wins — which is what survives a restart."""
    monkeypatch.setattr("agent_runtime.detector.state.DETECTOR_ENABLED_DEFAULT", True)
    await state.set_enabled(False)
    assert await state.is_enabled() is False
    await state.set_enabled(True)
    assert await state.is_enabled() is True


async def test_cursor_roundtrip_is_case_insensitive(state):
    await state.set_cursor("price_move", "aapl", {"last_session": "2026-08-28"})
    assert await state.get_cursor("price_move", "AAPL") == {"last_session": "2026-08-28"}


async def test_missing_cursor_reads_as_none(state):
    assert await state.get_cursor("price_move", "NVDA") is None


async def test_mark_fired_claims_an_event_exactly_once(state):
    assert await state.mark_fired("evt-1") is True
    assert await state.mark_fired("evt-1") is False


async def test_recent_events_are_newest_first(state):
    await state.record_event(_event("evt-1"))
    await state.record_event(_event("evt-2"))
    assert [e.event_id for e in await state.recent_events()] == ["evt-2", "evt-1"]


async def test_all_cursors_are_keyed_by_detector_and_symbol(state):
    await state.set_cursor("price_move", "AAPL", {"last_session": "2026-08-28"})
    await state.set_cursor("volume_spike", "NVDA", {"last_session": "2026-08-27"})
    assert await state.all_cursors() == {
        "price_move:AAPL": {"last_session": "2026-08-28"},
        "volume_spike:NVDA": {"last_session": "2026-08-27"},
    }


async def test_clear_cursors_removes_watermarks_but_not_the_switch(state):
    await state.set_enabled(True)
    await state.set_cursor("price_move", "AAPL", {"last_session": "2026-08-28"})
    assert await state.clear_cursors() == 1
    assert await state.get_cursor("price_move", "AAPL") is None
    assert await state.is_enabled() is True
