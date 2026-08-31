"""Tests for the detector control API.

These cover the operator surface: start/stop is a runtime switch rather than a
restart, and requesting a scan sends the event the Inngest functions listen for.
"""

from __future__ import annotations

from asyncio import run
from datetime import UTC, date, datetime

import fakeredis
import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import deps
from agent_runtime.api.app import app
from agent_runtime.constants import EVENT_DETECTOR_SCAN_REQUESTED
from agent_runtime.detector.models import DetectedEvent, EventKind

client = TestClient(app)


@pytest.fixture(autouse=True)
def _fake_redis(monkeypatch):
    """Point the shared Redis client at fakeredis for the whole module."""
    monkeypatch.setattr(deps, "trace_redis", fakeredis.FakeAsyncRedis())


@pytest.fixture(autouse=True)
def _mock_send(monkeypatch):
    """Stub the Inngest send so no real server is contacted."""
    sent: list = []

    async def fake_send(events, *args, **kwargs):
        sent.append(events)
        return ["evt-id"]

    monkeypatch.setattr(deps.inngest_client, "send", fake_send)
    return sent


@pytest.fixture(autouse=True)
def _watchlist(monkeypatch):
    """Use the shipped watchlist rather than the container's mount path."""
    monkeypatch.setattr(
        "agent_runtime.detector.config.WATCHLIST_PATH", "config/watchlist.yaml"
    )


def test_status_reports_the_switch_and_the_watchlist():
    body = client.get("/detector/status").json()
    assert body["enabled"] is False  # off until started
    assert "AAPL" in body["watchlist"]["symbols"]
    assert body["schedules"]["price_volume"]
    assert body["thresholds"]["price_sigma"] > 0
    assert body["recent_events"] == []


def test_status_reports_routing_separately():
    body = client.get("/detector/status").json()["routing"]
    assert body["enabled"] is False  # the expensive switch is off by default
    assert body["max_jobs_per_day"] > 0
    assert body["max_jobs_per_symbol_per_day"] > 0
    assert body["jobs_today"] == 0
    assert body["recent_decisions"] == []


def test_routing_starts_and_stops_independently_of_detection():
    """Detection is cheap; routing runs campaigns. They must switch separately."""
    client.post("/detector/start")
    assert client.post("/detector/routing/start").json()["enabled"] is True

    status = client.get("/detector/status").json()
    assert status["enabled"] is True
    assert status["routing"]["enabled"] is True

    assert client.post("/detector/routing/stop").json()["enabled"] is False
    status = client.get("/detector/status").json()
    assert status["enabled"] is True  # detection keeps running
    assert status["routing"]["enabled"] is False


def test_routings_endpoint_returns_recorded_decisions():
    from agent_runtime.detector.models import RoutingOutcome

    run(
        deps.detector_state().record_routing(
            RoutingOutcome(
                event_id="price_move:NVDA:2026-08-28",
                symbol="NVDA",
                status="submitted",
                job_id="job-1",
            )
        )
    )
    body = client.get("/detector/routings").json()
    assert [d["job_id"] for d in body] == ["job-1"]


def test_start_and_stop_flip_the_switch_without_a_restart():
    assert client.post("/detector/start").json()["enabled"] is True
    assert client.get("/detector/status").json()["enabled"] is True

    assert client.post("/detector/stop").json()["enabled"] is False
    assert client.get("/detector/status").json()["enabled"] is False


def test_requesting_a_scan_sends_the_scan_event(_mock_send):
    resp = client.post("/detector/scan", params={"scan": "price_volume", "force": True})
    assert resp.status_code == 202
    assert resp.json() == {
        "scan": "price_volume",
        "forced": True,
        "detail": resp.json()["detail"],
    }
    event = _mock_send[0]
    assert event.name == EVENT_DETECTOR_SCAN_REQUESTED
    assert event.data == {"scan": "price_volume", "force": True}


def test_scan_defaults_to_all_and_is_not_forced(_mock_send):
    client.post("/detector/scan")
    assert _mock_send[0].data == {"scan": "all", "force": False}


def test_an_unknown_scan_is_rejected(_mock_send):
    resp = client.post("/detector/scan", params={"scan": "nonsense"})
    assert resp.status_code == 422
    assert not _mock_send  # nothing was sent


def test_events_endpoint_returns_recorded_detections():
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
    run(deps.detector_state().record_event(event))

    body = client.get("/detector/events").json()
    assert [e["event_id"] for e in body] == ["price_move:AAPL:2026-08-28"]


def test_resetting_cursors_rearms_a_cold_start():
    run(deps.detector_state().set_cursor("price_move", "AAPL", {"last_session": "x"}))
    body = client.delete("/detector/cursors").json()
    assert body["cleared"] == 1
    assert client.get("/detector/status").json()["cursors"] == {}
