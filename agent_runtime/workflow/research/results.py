"""Sequential validation handoff and deterministic Research campaign summary.

This is deliberately the final boundary after discovery selection. It accepts
only frozen :class:`ValidationCandidate` records, runs the existing Validation
Team once for each in stable family order, and preserves every independent
verdict without ranking, selecting, or replacing a baseline.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date

from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.research.models import (
    CampaignOutcome,
    CampaignWindows,
    CandidateThesis,
    DiscoveryResult,
    FinalistValidationResult,
    ResearchCampaignResult,
    StrategyFamilySpec,
    StrategySelection,
    ValidationCandidate,
)
from agent_runtime.workflow.research.selection import validate_strategy_selection
from agent_runtime.workflow.research.specification import build_campaign_windows
from agent_runtime.workflow.validation.report import compile_validation_report
from agent_runtime.workflow.validation.results import ValidationRunResult
from agent_runtime.workflow.validation.team import run_validation_pipeline

FinalistValidator = Callable[
    [ValidationCandidate, date], Awaitable[ValidationRunResult]
]


async def run_validation_campaign(
    *,
    campaign_id: str,
    windows: CampaignWindows,
    theses: tuple[CandidateThesis, ...],
    strategy_families: tuple[StrategyFamilySpec, ...],
    discovery: DiscoveryResult,
    selection: StrategySelection | None,
    finalists: tuple[ValidationCandidate, ...],
    as_of_date: date,
    validate_finalist: FinalistValidator | None = None,
) -> ResearchCampaignResult:
    """Validate up to two selected candidates and return their summary payload.

    Candidates are always invoked sequentially in their frozen family order.
    The optional ``validate_finalist`` seam keeps ordinary tests offline while
    the production default delegates to ``run_validation_pipeline`` and
    compiles its complete report into a ``ValidationRunResult``.
    """
    _validate_campaign_handoff(
        campaign_id=campaign_id,
        discovery=discovery,
        selection=selection,
        finalists=finalists,
    )
    if windows != build_campaign_windows(as_of_date):
        raise ValueError("campaign windows must match the validation as_of_date")

    common = {
        "campaign_id": campaign_id,
        "windows": windows,
        "theses": theses,
        "strategy_families": strategy_families,
        "discovery": discovery,
        "selection": selection,
        "finalists": finalists,
    }
    if discovery.failure is not None:
        return ResearchCampaignResult(
            outcome=CampaignOutcome.DISCOVERY_INSUFFICIENT_EVIDENCE,
            limitations=(discovery.failure.message,),
            **common,
        )
    if not finalists:
        return ResearchCampaignResult(
            outcome=CampaignOutcome.NO_ELIGIBLE_FINALISTS,
            **common,
        )

    validate = validate_finalist or _run_finalist_validation
    validations: list[FinalistValidationResult] = []
    for finalist in finalists:
        hypothesis_id = finalist.hypothesis.hypothesis_id
        with trace_client.execution_scope(hypothesis_id):
            await _emit_campaign_stage(
                "finalist_validation",
                "started",
                text=hypothesis_id,
            )
            try:
                result = await validate(finalist, as_of_date)
            except Exception:
                await _emit_campaign_stage(
                    "finalist_validation",
                    "failed",
                    text=hypothesis_id,
                )
                raise
            await trace_client.emit_artifact(
                "finalist_validation",
                _compact_finalist_result(hypothesis_id, result),
                artifact_kind="finalist_validation_summary",
                actor="research_orchestrator",
            )
            await _emit_campaign_stage(
                "finalist_validation",
                "completed",
                text=hypothesis_id,
            )
        validations.append(
            FinalistValidationResult(
                hypothesis_id=hypothesis_id,
                result=result,
            )
        )

    return ResearchCampaignResult(
        outcome=CampaignOutcome.COMPLETED,
        validations=tuple(validations),
        **common,
    )


def _compact_finalist_result(
    hypothesis_id: str,
    result: ValidationRunResult,
) -> dict[str, object]:
    """Publish completed validation conclusions without duplicating chart series."""
    return {
        "hypothesis_id": hypothesis_id,
        "experiment_id": result.experiment.experiment_id,
        "experiment_status": result.experiment.status,
        "investigator_reports": [
            report.model_dump(mode="json") for report in result.investigator_reports
        ],
        "verdict": result.verdict.model_dump(mode="json"),
        "view_refs": [view.evidence_ref for view in result.report.views],
    }


async def _run_finalist_validation(
    finalist: ValidationCandidate,
    as_of_date: date,
) -> ValidationRunResult:
    """Run one frozen baseline with its preregistered sensitivity variants."""
    review = await run_validation_pipeline(
        finalist.hypothesis,
        as_of_date=as_of_date,
        parameter_variants=finalist.parameter_variants,
    )
    return ValidationRunResult(
        experiment=review.experiment,
        investigator_reports=review.investigator_reports,
        verdict=review.verdict,
        report=compile_validation_report(review),
    )


def _validate_campaign_handoff(
    *,
    campaign_id: str,
    discovery: DiscoveryResult,
    selection: StrategySelection | None,
    finalists: tuple[ValidationCandidate, ...],
) -> None:
    """Validate the immutable selection-to-validation boundary before I/O."""
    if not campaign_id.strip():
        raise ValueError("campaign_id must be non-empty")
    if discovery.specification.campaign_id != campaign_id:
        raise ValueError("campaign_id must match the frozen discovery specification")
    if len(finalists) > 2:
        raise ValueError("a validation campaign may contain at most two finalists")
    if discovery.failure is not None:
        if selection is not None or finalists:
            raise ValueError("a failed discovery result cannot enter validation")
        return
    if selection is None:
        if finalists:
            raise ValueError("validation finalists require a strategy selection")
        return

    validate_strategy_selection(selection, discovery)
    selected_ids = tuple(item.candidate_id for item in selection.selections)
    finalist_ids = tuple(item.hypothesis.hypothesis_id for item in finalists)
    if finalist_ids != selected_ids:
        raise ValueError(
            "validation finalists must exactly match the ordered selected candidates"
        )
    for finalist in finalists:
        lineage = finalist.discovery_lineage
        if (
            lineage.campaign_id != campaign_id
            or lineage.selected_candidate_id != finalist.hypothesis.hypothesis_id
        ):
            raise ValueError(
                "validation finalist lineage must match its campaign and baseline"
            )
async def _emit_campaign_stage(
    stage: str,
    status: str,
    *,
    text: str | None = None,
) -> None:
    """Emit Research-owned lifecycle events around sequential finalist runs."""
    detail = status if text is None else f"{status}; {text}"
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor="research_orchestrator",
            name=stage,
            text=detail,
        )
    )
