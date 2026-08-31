"""Workflow entrypoint.

``run_workflow`` is the seam the sandbox process invokes per job.  It routes a
job to the existing Analyst Team, the typed Validation Team, or the typed
Research campaign and returns a versioned transport envelope.  It runs inside the per-job
``alphaagent-workflow`` container, so the injected ``secrets`` (including
``GEMINI_API_KEY``) are already in the environment for the SDK to read.
"""

from __future__ import annotations

import asyncio
from datetime import date

from agent_runtime.models import (
    AnalystBundleResult,
    JobResultEnvelope,
    JobSpec,
    TraceEvent,
    WorkflowKind,
)
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.analyst.schema import AnalystTeamBundle
from agent_runtime.workflow.research.models import (
    AnalystOutput,
    EvidenceFinding,
    ResearchEvidence,
    ResearchJobRequest,
    ResearchTeamInput,
)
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
                analyst_reports=[
                    r.model_dump(mode="json") for r in bundle.analyst_reports
                ],
                evidence=[e.model_dump(mode="json") for e in bundle.evidence],
            ),
        )

    if spec.workflow_kind is WorkflowKind.FULL:
        research_result = asyncio.run(_run_full_workflow(spec, skills))
        return JobResultEnvelope(
            kind="research_campaign",
            payload=research_result,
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


async def _run_full_workflow(spec: JobSpec, skills: list[str]):
    """Run the competition-demo Analyst-to-Research handoff in one job.

    This intentionally treats analyst claims as Research evidence and skips the
    historical cutoff check. The direct Research workflow retains that check.
    """
    campaign_date = date.today()
    await _emit_full_stage("analyst_handoff", "started")
    bundle = await run_analysis_team(spec.message, spec.history, skills)
    research_input = _research_input_from_analyst_bundle(bundle, campaign_date)
    await trace_client.emit(
        TraceEvent(
            kind="text",
            actor="analyst_handoff",
            text=research_input.model_dump_json(),
        )
    )
    await _emit_full_stage(
        "analyst_handoff",
        "completed",
        text=(
            f"reports={len(research_input.analyst_reports)}; "
            f"evidence={len(research_input.evidence)}; cutoff=enforcement-disabled"
        ),
    )
    request = ResearchJobRequest.model_validate(
        {
            "research_input": research_input,
            "as_of_date": campaign_date,
        },
        context={"enforce_evidence_cutoff": False},
    )
    return await run_research_campaign(request, enforce_evidence_cutoff=False)


def _research_input_from_analyst_bundle(
    bundle: AnalystTeamBundle, observation_end_date: date
) -> ResearchTeamInput:
    """Adapt the current lightweight Analyst bundle to a Research handoff."""
    return ResearchTeamInput(
        research_question=bundle.research_question,
        analyst_reports=tuple(
            AnalystOutput(
                analyst=report.analyst,
                findings=tuple(
                    EvidenceFinding(
                        evidence_id=finding.evidence_id,
                        claim=finding.claim,
                    )
                    for finding in report.findings
                ),
                limitations=tuple(report.limitations),
            )
            for report in bundle.analyst_reports
        ),
        evidence=tuple(
            ResearchEvidence(
                evidence_id=evidence.evidence_id,
                observation_end_date=observation_end_date,
                data=evidence.data,
            )
            for evidence in bundle.evidence
        ),
    )


async def _emit_full_stage(stage: str, status: str, *, text: str | None = None) -> None:
    """Emit the narrow boundary between Analyst and Research for full demos."""
    detail = status if text is None else f"{status}; {text}"
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor="full_flow_orchestrator",
            name=stage,
            text=detail,
        )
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
