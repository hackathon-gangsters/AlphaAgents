"""Tests for the runtime job contract models."""

from __future__ import annotations

from datetime import date

import pytest

from agent_runtime.models import (
    AnalystTextResult,
    JobRecord,
    JobResultEnvelope,
    JobSpec,
    JobStatus,
    Message,
    ValidationJobRequest,
    WorkflowKind,
)
from agent_runtime.tests.fixtures.research import insufficient_campaign, research_request
from agent_runtime.tests.fixtures.validation import FROZEN_HYPOTHESIS
from agent_runtime.workflow.research.models import ResearchJobRequest


def test_jobspec_defaults():
    spec = JobSpec(session_id="s1", message="hi")
    assert spec.skills == []
    assert spec.params == {}
    assert spec.history == []
    assert spec.workflow_kind is WorkflowKind.ANALYST


def test_jobspec_accepts_history():
    spec = JobSpec(
        session_id="s1",
        message="hi",
        history=[
            Message(role="user", content="prev question"),
            Message(role="assistant", content="prev answer"),
        ],
    )
    assert len(spec.history) == 2
    assert spec.history[0].role == "user"
    assert spec.history[1].content == "prev answer"


def test_jobspec_history_json_roundtrip():
    spec = JobSpec(
        session_id="s1",
        message="hi",
        history=[Message(role="user", content="prev")],
    )
    restored = JobSpec.model_validate_json(spec.model_dump_json())
    assert restored.history[0].role == "user"
    assert restored.history[0].content == "prev"


def test_jobspec_validation_workflow_selector_roundtrips_without_changing_default():
    spec = JobSpec(
        session_id="s1",
        message="validate",
        workflow_kind="validation",
        validation_request=ValidationJobRequest(hypothesis=FROZEN_HYPOTHESIS),
    )
    restored = JobSpec.model_validate_json(spec.model_dump_json())
    assert restored.workflow_kind is WorkflowKind.VALIDATION
    assert restored.validation_request is not None
    assert restored.validation_request.hypothesis == FROZEN_HYPOTHESIS
    assert restored.validation_request.as_of_date == date.today()


def test_jobspec_full_workflow_uses_only_the_existing_message_fields():
    spec = JobSpec(
        session_id="full-model",
        message="test the complete flow",
        workflow_kind="full",
    )

    assert spec.workflow_kind is WorkflowKind.FULL
    assert spec.validation_request is None
    assert spec.research_request is None

    with pytest.raises(ValueError, match="full jobs cannot include"):
        JobSpec(
            session_id="full-model",
            message="test the complete flow",
            workflow_kind="full",
            research_request=research_request(),
        )


def test_validation_request_persists_as_of_date_and_rejects_future_dates():
    request = ValidationJobRequest(
        hypothesis=FROZEN_HYPOTHESIS,
        as_of_date=date(2025, 1, 1),
    )
    assert (
        ValidationJobRequest.model_validate_json(request.model_dump_json()) == request
    )

    try:
        ValidationJobRequest(hypothesis=FROZEN_HYPOTHESIS, as_of_date=date(2999, 1, 1))
    except ValueError as exc:
        assert "as_of_date" in str(exc)
    else:
        raise AssertionError("future as_of_date was accepted")


def test_validation_request_canonicalizes_benchmark_alias_at_entry():
    request = ValidationJobRequest(
        hypothesis=FROZEN_HYPOTHESIS.model_copy(update={"benchmark": "spx"}),
        as_of_date=date(2025, 1, 1),
    )

    assert request.hypothesis.benchmark == "^GSPC"


def test_research_request_defaults_and_canonicalizes_its_runtime_benchmark():
    assert research_request().benchmark == "SPY"

    canonical = ResearchJobRequest(
        research_input=research_request().research_input,
        as_of_date=research_request().as_of_date,
        benchmark="SPX",
    )
    assert canonical.benchmark == "^GSPC"

    with pytest.raises(ValueError, match="invalid Yahoo Finance symbol"):
        ResearchJobRequest(
            research_input=research_request().research_input,
            as_of_date=research_request().as_of_date,
            benchmark="SPX;DROP",
        )


def test_research_workflow_request_and_result_roundtrip():
    request = research_request()
    spec = JobSpec(
        session_id="research-model",
        message="ignored typed input",
        workflow_kind="research",
        research_request=request,
    )
    restored_spec = JobSpec.model_validate_json(spec.model_dump_json())
    assert restored_spec.workflow_kind is WorkflowKind.RESEARCH
    assert restored_spec.research_request == request

    result = JobResultEnvelope(
        kind="research_campaign",
        payload=insufficient_campaign(),
    )
    assert JobResultEnvelope.model_validate_json(result.model_dump_json()) == result


def test_jobspec_requires_a_typed_request_for_validation_jobs():
    try:
        JobSpec(session_id="s1", message="validate", workflow_kind="validation")
    except ValueError as exc:
        assert "validation_request" in str(exc)
    else:
        raise AssertionError("validation job without a typed request was accepted")


def test_jobspec_rejects_validation_request_on_analyst_job():
    try:
        JobSpec(
            session_id="s1",
            message="analyze",
            validation_request={"hypothesis": FROZEN_HYPOTHESIS},
        )
    except ValueError as exc:
        assert "analyst jobs" in str(exc)
    else:
        raise AssertionError("analyst job accepted a validation request")


def test_jobspec_requires_exactly_one_matching_typed_request():
    request = research_request()
    with pytest.raises(ValueError, match="research_request"):
        JobSpec(session_id="s1", message="research", workflow_kind="research")
    with pytest.raises(ValueError, match="received validation_request"):
        JobSpec(
            session_id="s1",
            message="research",
            workflow_kind="research",
            validation_request={"hypothesis": FROZEN_HYPOTHESIS},
        )
    with pytest.raises(ValueError, match="exactly validation_request"):
        JobSpec(
            session_id="s1",
            message="validation",
            workflow_kind="validation",
            validation_request={"hypothesis": FROZEN_HYPOTHESIS},
            research_request=request,
        )
    with pytest.raises(ValueError, match="analyst jobs cannot include research_request"):
        JobSpec(
            session_id="s1",
            message="analyst",
            research_request=request,
        )


def test_jobrecord_generates_unique_ids():
    a = JobRecord(spec=JobSpec(session_id="s1", message="hi"))
    b = JobRecord(spec=JobSpec(session_id="s1", message="hi"))
    assert a.job_id != b.job_id
    assert a.status is JobStatus.QUEUED
    assert a.result is None and a.error is None


def test_jobrecord_touch_advances_updated_at():
    rec = JobRecord(spec=JobSpec(session_id="s1", message="hi"))
    before = rec.updated_at
    rec.updated_at = 0.0  # force an older timestamp
    rec.touch()
    assert rec.updated_at >= before


def test_jobrecord_json_roundtrip_preserves_state():
    rec = JobRecord(
        spec=JobSpec(session_id="s1", message="hi", skills=["demo"]),
        status=JobStatus.SUCCEEDED,
        result=JobResultEnvelope(
            kind="analyst_text",
            payload=AnalystTextResult(text="# done"),
        ),
    )
    restored = JobRecord.model_validate_json(rec.model_dump_json())
    assert restored.job_id == rec.job_id
    assert restored.status is JobStatus.SUCCEEDED
    assert restored.result is not None
    assert restored.result.kind == "analyst_text"
    assert restored.result.payload == AnalystTextResult(text="# done")
    assert restored.spec.skills == ["demo"]


def test_jobrecord_upgrades_a_legacy_analyst_text_result():
    record = JobRecord.model_validate(
        {
            "job_id": "legacy-job",
            "spec": {"session_id": "s1", "message": "hi"},
            "result": "# legacy answer",
        }
    )

    assert record.result == JobResultEnvelope(
        kind="analyst_text",
        payload=AnalystTextResult(text="# legacy answer"),
    )


def test_job_result_envelope_rejects_a_payload_for_the_wrong_kind():
    try:
        JobResultEnvelope(
            kind="validation_run",
            payload=AnalystTextResult(text="not a validation run"),
        )
    except ValueError as exc:
        assert "invalid payload" in str(exc)
    else:
        raise AssertionError("mismatched result kind and payload was accepted")


def test_job_result_envelope_uses_the_explicit_kind_to_model_mapping():
    try:
        JobResultEnvelope(kind="research_campaign", payload=AnalystTextResult(text="no"))
    except ValueError as exc:
        assert "research_campaign result has an invalid payload" in str(exc)
    else:
        raise AssertionError("mismatched research result kind was accepted")
