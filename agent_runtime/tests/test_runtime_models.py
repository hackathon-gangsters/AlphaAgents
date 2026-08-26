"""Tests for the runtime job contract models."""

from __future__ import annotations

from agent_runtime.models import (
    JobRecord,
    JobSpec,
    JobStatus,
    Message,
    WorkflowKind,
)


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
    spec = JobSpec(session_id="s1", message="validate", workflow_kind="validation")
    restored = JobSpec.model_validate_json(spec.model_dump_json())
    assert restored.workflow_kind is WorkflowKind.VALIDATION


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
        result="# done",
    )
    restored = JobRecord.model_validate_json(rec.model_dump_json())
    assert restored.job_id == rec.job_id
    assert restored.status is JobStatus.SUCCEEDED
    assert restored.result == "# done"
    assert restored.spec.skills == ["demo"]
