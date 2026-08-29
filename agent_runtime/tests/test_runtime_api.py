"""Tests for the runtime HTTP API using FastAPI's TestClient.

`POST /jobs` persists a QUEUED record and sends an ``agent/job.submitted``
event; we mock ``inngest_client.send`` so tests don't need a running Inngest
server, and assert the record is QUEUED + the event was sent.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent_runtime.api import deps
from agent_runtime.api.app import app
from agent_runtime.tests.fixtures.research import research_request

client = TestClient(app)


@pytest.fixture(autouse=True)
def _mock_send(monkeypatch):
    """Stub the Inngest send so no real server is contacted."""
    sent: list = []

    async def fake_send(events, *args, **kwargs):
        sent.append(events)
        return ["evt-id"]

    monkeypatch.setattr(deps.inngest_client, "send", fake_send)
    return sent


def test_health():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_submit_job_returns_queued_and_sends_event(_mock_send):
    resp = client.post("/jobs", json={"session_id": "s1", "message": "hi"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "queued"
    assert body["job_id"]
    assert body["spec"]["session_id"] == "s1"
    assert len(_mock_send) == 1  # exactly one event sent


def test_get_job_roundtrip(_mock_send):
    submit = client.post(
        "/jobs", json={"session_id": "s2", "message": "hi", "skills": ["demo"]}
    )
    job_id = submit.json()["job_id"]

    resp = client.get(f"/jobs/{job_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["job_id"] == job_id
    assert body["spec"]["skills"] == ["demo"]
    assert body["status"] == "queued"  # unchanged until the function runs


def test_submit_job_with_history(_mock_send):
    resp = client.post(
        "/jobs",
        json={
            "session_id": "s3",
            "message": "hi",
            "history": [{"role": "user", "content": "prev"}],
        },
    )
    assert resp.status_code == 201
    assert resp.json()["spec"]["history"][0]["role"] == "user"


def test_submit_typed_research_job(_mock_send):
    request = research_request().model_dump(mode="json")
    resp = client.post(
        "/jobs",
        json={
            "session_id": "research-api",
            "message": "typed research request",
            "workflow_kind": "research",
            "research_request": request,
        },
    )

    assert resp.status_code == 201
    body = resp.json()
    assert body["spec"]["workflow_kind"] == "research"
    assert body["spec"]["research_request"]["as_of_date"] == "2026-01-01"


def test_submit_full_job_without_an_extra_request(_mock_send):
    resp = client.post(
        "/jobs",
        json={
            "session_id": "full-api",
            "message": "test the complete flow",
            "workflow_kind": "full",
        },
    )

    assert resp.status_code == 201
    body = resp.json()
    assert body["spec"]["workflow_kind"] == "full"
    assert body["spec"]["validation_request"] is None
    assert body["spec"]["research_request"] is None


def test_get_unknown_job_404():
    resp = client.get("/jobs/nope")
    assert resp.status_code == 404
