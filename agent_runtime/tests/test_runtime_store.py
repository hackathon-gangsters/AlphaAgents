"""Tests for the JobStore implementations (in-memory + Redis via fakeredis)."""

from __future__ import annotations

import fakeredis
import pytest

from agent_runtime.models import (
    AnalystTextResult,
    JobRecord,
    JobResultEnvelope,
    JobSpec,
    JobStatus,
)
from agent_runtime.store import InMemoryJobStore, RedisJobStore
from agent_runtime.tests.fixtures.research import insufficient_campaign, research_request
from agent_runtime.tests.fixtures.validation import FROZEN_HYPOTHESIS
from agent_runtime.tests.test_validation_report import _review
from agent_runtime.workflow.validation.report import compile_validation_report
from agent_runtime.workflow.validation.results import ValidationRunResult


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
    rec.result = JobResultEnvelope(
        kind="analyst_text", payload=AnalystTextResult(text="# out")
    )
    await store.save(rec)

    got = await store.get(rec.job_id)
    assert got.status is JobStatus.SUCCEEDED
    assert got.result == JobResultEnvelope(
        kind="analyst_text", payload=AnalystTextResult(text="# out")
    )


async def test_memory_store_isolation():
    """Mutating a returned record must not corrupt stored state."""
    store = InMemoryJobStore()
    rec = _record()
    await store.create(rec)
    got = await store.get(rec.job_id)
    got.status = JobStatus.FAILED  # mutate the copy
    assert (await store.get(rec.job_id)).status is JobStatus.QUEUED


async def test_store_roundtrips_full_validation_result(store):
    review = _review()
    result = JobResultEnvelope(
        kind="validation_run",
        payload=ValidationRunResult(
            experiment=review.experiment,
            investigator_reports=review.investigator_reports,
            verdict=review.verdict,
            report=compile_validation_report(review),
        ),
    )
    record = JobRecord(
        spec=JobSpec(
            session_id="validation-store",
            message="validate",
            workflow_kind="validation",
            validation_request={"hypothesis": FROZEN_HYPOTHESIS},
        ),
        status=JobStatus.SUCCEEDED,
        result=result,
    )

    await store.create(record)
    restored = await store.get(record.job_id)

    assert restored is not None
    assert restored.result == result
    assert restored.result.payload.experiment.evidence is not None


async def test_store_roundtrips_research_campaign_result(store):
    result = JobResultEnvelope(
        kind="research_campaign",
        payload=insufficient_campaign(),
    )
    record = JobRecord(
        spec=JobSpec(
            session_id="research-store",
            message="research",
            workflow_kind="research",
            research_request=research_request(),
        ),
        status=JobStatus.SUCCEEDED,
        result=result,
    )

    await store.create(record)
    restored = await store.get(record.job_id)

    assert restored is not None
    assert restored.spec.research_request == research_request()
    assert restored.result == result
