"""Phase 7 tests for validation routing at the in-container workflow seam."""

from __future__ import annotations

from datetime import date

from agent_runtime.models import JobSpec
from agent_runtime.tests.fixtures.validation import FROZEN_HYPOTHESIS
from agent_runtime.tests.test_validation_report import _review
from agent_runtime.workflow import base
from agent_runtime.workflow.validation.results import ValidationRunResult


def test_run_workflow_routes_validation_request_and_preserves_report(monkeypatch):
    review = _review()
    seen: dict[str, object] = {}

    async def fake_pipeline(hypothesis, *, as_of_date):
        seen["hypothesis"] = hypothesis
        seen["as_of_date"] = as_of_date
        return review

    monkeypatch.setattr(base, "run_validation_pipeline", fake_pipeline)
    monkeypatch.setattr(
        base,
        "run_analysis_team",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("wrong route")),
    )
    spec = JobSpec(
        session_id="validation-job",
        message="this text must not become validation input",
        workflow_kind="validation",
        validation_request={
            "hypothesis": FROZEN_HYPOTHESIS,
            "as_of_date": date(2025, 1, 1),
        },
    )

    result = base.run_workflow(spec, skills=["unused"], secrets={})

    assert seen["hypothesis"] == FROZEN_HYPOTHESIS
    assert seen["as_of_date"] == date(2025, 1, 1)
    assert result.schema_version == "1"
    assert result.kind == "validation_run"
    assert isinstance(result.payload, ValidationRunResult)
    assert result.payload.experiment == review.experiment
    assert result.payload.report.experiment_id == review.experiment.experiment_id
    assert result.payload.experiment.evidence is not None


def test_validation_workflow_traces_report_completion(monkeypatch):
    review = _review()
    emitted = []

    async def fake_pipeline(hypothesis, *, as_of_date):
        assert hypothesis == FROZEN_HYPOTHESIS
        assert as_of_date == date(2025, 1, 1)
        return review

    async def fake_emit(event):
        emitted.append(event)

    monkeypatch.setattr(base, "run_validation_pipeline", fake_pipeline)
    monkeypatch.setattr(base.trace_client, "emit", fake_emit)

    result = base.run_workflow(
        JobSpec(
            session_id="validation-report-trace",
            message="irrelevant",
            workflow_kind="validation",
            validation_request={
                "hypothesis": FROZEN_HYPOTHESIS,
                "as_of_date": date(2025, 1, 1),
            },
        ),
        skills=[],
        secrets={},
    )

    assert isinstance(result.payload, ValidationRunResult)
    assert [(event.kind, event.name, event.text) for event in emitted] == [
        ("workflow_stage", "report", "completed")
    ]
