"""Tests for the Inngest agent-workflow function (execute seam).

``run_in_sandbox`` is mocked so these stay Docker-free; the real container path
is covered by ``test_runtime_sandbox_runner.py``.
"""

from __future__ import annotations

import pytest

from agent_runtime.inngest_function import agent_workflow as fx
from agent_runtime.models import (
    AnalystTextResult,
    JobRecord,
    JobResultEnvelope,
    JobSpec,
    JobStatus,
)
from agent_runtime.tests.fixtures.validation import FROZEN_HYPOTHESIS
from agent_runtime.tests.fixtures.research import insufficient_campaign, research_request
from agent_runtime.tests.test_validation_report import _review
from agent_runtime.workflow.validation.report import compile_validation_report
from agent_runtime.workflow.validation.results import ValidationRunResult


async def _new_job(**spec_kwargs) -> JobRecord:
    rec = JobRecord(spec=JobSpec(session_id="s1", message="hi", **spec_kwargs))
    await fx.store.create(rec)
    return rec


async def test_execute_job_succeeds(monkeypatch):
    captured: dict = {}

    def fake_sandbox(spec, skills, secrets, job_id, run_id):
        captured.update(job_id=job_id, run_id=run_id, skills=skills)
        return JobResultEnvelope(
            kind="analyst_text",
            payload=AnalystTextResult(text="# sandbox out"),
        )

    monkeypatch.setattr(fx, "run_in_sandbox", fake_sandbox)
    rec = await _new_job()
    out = await fx.execute_job(rec.job_id, "run-1")

    assert out == {"job_id": rec.job_id, "status": "succeeded"}
    saved = await fx.store.get(rec.job_id)
    assert saved.status is JobStatus.SUCCEEDED
    assert saved.result == JobResultEnvelope(
        kind="analyst_text",
        payload=AnalystTextResult(text="# sandbox out"),
    )
    # execute_job passes job_id + run_id (and resolved skill names) into the sandbox.
    assert captured["job_id"] == rec.job_id
    assert captured["run_id"] == "run-1"
    assert isinstance(captured["skills"], list)


async def test_execute_job_missing_id():
    out = await fx.execute_job("does-not-exist")
    assert out["status"] == "missing"


async def test_execute_job_sandbox_error(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(fx, "run_in_sandbox", boom)
    rec = await _new_job()
    out = await fx.execute_job(rec.job_id)

    assert out["status"] == "failed"
    saved = await fx.store.get(rec.job_id)
    assert saved.status is JobStatus.FAILED
    assert "kaboom" in saved.error


async def test_execute_job_reraises_retryable_agent_failure(monkeypatch):
    events = []

    def transient_failure(*args, **kwargs):
        del args, kwargs
        raise RuntimeError(
            "sandbox exited 1: AgentInvocationError: ChunkedEncodingError: "
            "Response ended prematurely"
        )

    class _TraceStore:
        async def append_event(self, job_id, event):
            events.append((job_id, event))

    monkeypatch.setattr(fx, "run_in_sandbox", transient_failure)
    monkeypatch.setattr(fx.deps, "trace_store", _TraceStore)
    rec = await _new_job()

    with pytest.raises(RuntimeError, match="ChunkedEncodingError"):
        await fx.execute_job(rec.job_id, durable_attempt=0)

    saved = await fx.store.get(rec.job_id)
    assert saved.status is JobStatus.RUNNING
    assert "AgentInvocationError" in (saved.error or "")
    assert len(events) == 1
    assert events[0][1].kind == "diagnostic"
    assert events[0][1].name == "durable_retry"


def test_provider_bad_request_is_not_a_durable_retry():
    error = RuntimeError(
        "sandbox exited 1: AgentInvocationError: AntigravityConnectionError: "
        "request failed (code 400): thinking_level is not supported"
    )

    assert fx._is_retryable_agent_failure(error) is False


async def test_execute_job_records_exhausted_retryable_agent_failure(monkeypatch):
    events = []

    def transient_failure(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("sandbox exited 1: ChunkedEncodingError")

    class _TraceStore:
        async def append_event(self, job_id, event):
            events.append((job_id, event))

    monkeypatch.setattr(fx, "run_in_sandbox", transient_failure)
    monkeypatch.setattr(fx.deps, "trace_store", _TraceStore)
    rec = await _new_job()

    result = await fx.execute_job(
        rec.job_id, durable_attempt=fx._DURABLE_RETRY_COUNT
    )

    saved = await fx.store.get(rec.job_id)
    assert result == {"job_id": rec.job_id, "status": "failed"}
    assert saved.status is JobStatus.FAILED
    assert [event.kind for _, event in events] == ["done"]


async def test_execute_validation_job_persists_complete_api_payload(monkeypatch):
    review = _review()
    expected = JobResultEnvelope(
        kind="validation_run",
        payload=ValidationRunResult(
            experiment=review.experiment,
            investigator_reports=review.investigator_reports,
            verdict=review.verdict,
            report=compile_validation_report(review),
        ),
    )

    def fake_sandbox(*args, **kwargs):
        del args, kwargs
        return expected

    monkeypatch.setattr(fx, "run_in_sandbox", fake_sandbox)
    rec = await _new_job(
        workflow_kind="validation",
        validation_request={"hypothesis": FROZEN_HYPOTHESIS},
    )

    out = await fx.execute_job(rec.job_id, "validation-run")

    saved = await fx.store.get(rec.job_id)
    assert out == {"job_id": rec.job_id, "status": "succeeded"}
    assert saved.status is JobStatus.SUCCEEDED
    assert saved.result == expected
    assert saved.result.payload.experiment.data_snapshot is not None
    assert saved.result.payload.experiment.evidence is not None


async def test_execute_research_job_persists_campaign_payload(monkeypatch):
    expected = JobResultEnvelope(
        kind="research_campaign",
        payload=insufficient_campaign(),
    )

    def fake_sandbox(*args, **kwargs):
        del args, kwargs
        return expected

    monkeypatch.setattr(fx, "run_in_sandbox", fake_sandbox)
    rec = await _new_job(
        workflow_kind="research",
        research_request=research_request(),
    )

    out = await fx.execute_job(rec.job_id, "research-run")

    saved = await fx.store.get(rec.job_id)
    assert out == {"job_id": rec.job_id, "status": "succeeded"}
    assert saved.status is JobStatus.SUCCEEDED
    assert saved.result == expected
