"""Workflow entrypoint.

``run_workflow`` is the seam the sandbox process invokes per job.  It routes a
job to the existing Analyst Team, the typed Validation Team, or the typed
Research campaign and returns a versioned transport envelope.  It runs inside the per-job
``k2-workflow`` container, so the injected ``secrets`` (including
``GEMINI_API_KEY``) are already in the environment for the SDK to read.
"""

from __future__ import annotations

import asyncio

from agent_runtime.models import (
    AnalystBundleResult,
    AnalystTextResult,
    JobResultEnvelope,
    JobSpec,
    TraceEvent,
    WorkflowKind,
)
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.research.workflow import run_research_campaign
from agent_runtime.workflow.team import run_analysis_team
from agent_runtime.workflow.validation.report import compile_validation_report
from agent_runtime.workflow.validation.results import ValidationRunResult
from agent_runtime.workflow.validation.team import run_validation_pipeline


def run_workflow(
    spec: JobSpec,
    skills: list[str],
    secrets: dict[str, str],
) -> JobResultEnvelope:
    """Execute the workflow selected by ``spec`` and return its typed result.

    Args:
        spec: the submitted job request (``message`` is the task, ``history`` the
            prior turns).
        skills: resolved skill names available for this run.
        secrets: forwarded secrets (already in ``os.environ`` for the SDK).

    Returns:
        A versioned envelope that remains JSON-safe across the sandbox boundary.
    """
    if spec.workflow_kind is WorkflowKind.ANALYST:
        bundle = asyncio.run(run_analysis_team(spec.message, spec.history, skills))
        return JobResultEnvelope(
            kind="analyst_bundle",
            payload=AnalystBundleResult(
                research_question=bundle.research_question,
                analyst_reports=[r.model_dump(mode="json") for r in bundle.analyst_reports],
                evidence=[e.model_dump(mode="json") for e in bundle.evidence],
            ),
        )

    if spec.workflow_kind is WorkflowKind.VALIDATION:
        request = spec.validation_request
        if request is None:  # Defensive guard for callers that bypass Pydantic.
            raise ValueError("validation jobs require validation_request")
        validation_result = asyncio.run(
            _run_validation_workflow(request.hypothesis, request.as_of_date)
        )
        return JobResultEnvelope(
            kind="validation_run",
            payload=validation_result,
        )

    request = spec.research_request
    if request is None:  # Defensive guard for callers that bypass Pydantic.
        raise ValueError("research jobs require research_request")
    research_result = asyncio.run(run_research_campaign(request))
    return JobResultEnvelope(
        kind="research_campaign",
        payload=research_result,
    )


async def _run_validation_workflow(hypothesis, as_of_date) -> ValidationRunResult:
    """Run and trace the final deterministic report-compilation boundary."""
    review = await run_validation_pipeline(hypothesis, as_of_date=as_of_date)
    report = compile_validation_report(review)
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor="validation_orchestrator",
            name="report",
            text="completed",
        )
    )
    return ValidationRunResult(
        experiment=review.experiment,
        investigator_reports=review.investigator_reports,
        verdict=review.verdict,
        report=report,
    )
