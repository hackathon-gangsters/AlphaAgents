"""Tests for the trace model, store.list, and the Redis Streams trace helpers."""

from __future__ import annotations

import fakeredis
import pytest
from fastapi.testclient import TestClient
from redis.exceptions import TimeoutError as RedisTimeoutError

from agent_runtime.api import deps
from agent_runtime.api.app import app
from agent_runtime.models import JobRecord, JobSpec, TraceEvent
from agent_runtime.store import InMemoryJobStore, RedisJobStore
from agent_runtime.trace import TraceStore


# --- model ---
def test_trace_event_defaults():
    ev = TraceEvent(kind="tool_call", name="search_web")
    assert ev.actor == "orchestrator"
    assert ev.text is None
    assert ev.attempt is None
    assert ev.execution_id is None
    assert ev.ts > 0


def test_jobrecord_has_no_trace_field():
    # Trace lives only in the Redis stream (served via SSE), not on the record.
    assert "trace" not in JobRecord.model_fields


# --- store.list ---
@pytest.fixture(params=["memory", "redis"])
def store(request):
    if request.param == "redis":
        return RedisJobStore(fakeredis.FakeAsyncRedis(), prefix="test:job:")
    return InMemoryJobStore()


async def test_store_list_newest_first(store):
    ids = []
    for i in range(3):
        rec = JobRecord(spec=JobSpec(session_id=f"s{i}", message="hi"))
        rec.created_at = float(i)  # 0,1,2
        await store.create(rec)
        ids.append(rec.job_id)

    listed = await store.list(limit=10)
    assert [r.job_id for r in listed] == list(reversed(ids))  # newest first
    assert len(await store.list(limit=2)) == 2


# --- trace stream helpers ---
async def test_append_and_read_all():
    store = TraceStore(fakeredis.FakeAsyncRedis())
    await store.append_event("j1", TraceEvent(kind="thought", text="hmm"))
    await store.append_event("j1", TraceEvent(kind="tool_call", name="search_web"))
    events = await store.read_all("j1")
    assert [e.kind for e in events] == ["thought", "tool_call"]
    assert events[1].name == "search_web"


async def test_trace_event_round_trips_progressive_fields():
    store = TraceStore(fakeredis.FakeAsyncRedis())
    event = TraceEvent(
        kind="artifact",
        name="thesis_researcher",
        text='{"schema_version":"1","kind":"thesis_research_result","payload":{}}',
        attempt=2,
        execution_id="candidate-base",
    )
    await store.append_event("progressive", event)
    assert await store.read_all("progressive") == [event]


async def test_stream_events_replays_then_stops_on_done():
    store = TraceStore(fakeredis.FakeAsyncRedis())
    await store.append_event("j2", TraceEvent(kind="text", text="a"))
    await store.append_event("j2", TraceEvent(kind="done"))

    seen = []
    async for ev in store.stream_events("j2", block_ms=50):
        seen.append(ev.kind)
    assert seen == ["text", "done"]  # replay then terminate on done


async def test_stream_events_keeps_tailing_after_redis_socket_timeout():
    class TimeoutThenDoneRedis:
        def __init__(self):
            self.reads = 0

        async def xrange(self, _key):
            return []

        async def xread(self, _streams, *, block, count):
            assert block == 50
            assert count == 50
            self.reads += 1
            if self.reads == 1:
                raise RedisTimeoutError("socket timeout")
            done = TraceEvent(kind="done").model_dump_json()
            return [(b"trace", [(b"1-0", {b"e": done.encode()})])]

    redis = TimeoutThenDoneRedis()
    store = TraceStore(redis)
    seen = []
    async for event in store.stream_events("j3", block_ms=50):
        seen.append(event.kind)

    assert seen == ["done"]
    assert redis.reads == 2


# --- API ---
client = TestClient(app)


def test_list_jobs_endpoint_returns_records():
    resp = client.get("/jobs")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)
    for row in body:
        assert "trace" not in row  # trace lives in the Redis stream, not the record


def test_collect_trace_endpoint(monkeypatch):
    fake = fakeredis.FakeAsyncRedis()
    monkeypatch.setattr(deps, "trace_redis", fake)
    resp = client.post(
        "/internal/trace/jobX", json={"kind": "tool_call", "name": "search_web"}
    )
    assert resp.status_code == 204
