"""Tests for the JobStore implementations (in-memory + Redis via fakeredis)."""

from __future__ import annotations

import fakeredis
import pytest

from agent_runtime.models import JobRecord, JobSpec, JobStatus
from agent_runtime.store import InMemoryJobStore, RedisJobStore


def _record() -> JobRecord:
    return JobRecord(spec=JobSpec(session_id="s1", message="hi"))


@pytest.fixture(params=["memory", "redis"])
def store(request):
    if request.param == "redis":
        return RedisJobStore(fakeredis.FakeAsyncRedis(), prefix="test:job:")
    return InMemoryJobStore()


async def test_create_and_get(store):
    rec = _record()
    await store.create(rec)
    got = await store.get(rec.job_id)
    assert got is not None
    assert got.job_id == rec.job_id
    assert got.status is JobStatus.QUEUED


async def test_get_unknown_returns_none(store):
    assert await store.get("does-not-exist") is None


async def test_save_updates_status_and_result(store):
    rec = _record()
    await store.create(rec)
    rec.status = JobStatus.SUCCEEDED
    rec.result = "# out"
    await store.save(rec)

    got = await store.get(rec.job_id)
    assert got.status is JobStatus.SUCCEEDED
    assert got.result == "# out"


async def test_memory_store_isolation():
    """Mutating a returned record must not corrupt stored state."""
    store = InMemoryJobStore()
    rec = _record()
    await store.create(rec)
    got = await store.get(rec.job_id)
    got.status = JobStatus.FAILED  # mutate the copy
    assert (await store.get(rec.job_id)).status is JobStatus.QUEUED
