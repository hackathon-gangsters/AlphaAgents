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
    DiscoveryResult,
    CandidateValidationResult,
    ResearchCampaignResult,
    StrategySelection,
    ThesisArtifactRecord,
    ThesisStrategyRecord,
    ValidationCandidate,
)
from agent_runtime.workflow.research.selection import validate_strategy_selection
from agent_runtime.workflow.research.specification import build_campaign_windows
from agent_runtime.workflow.validation.report import compile_validation_report
from agent_runtime.workflow.validation.results import ValidationRunResult
from agent_runtime.workflow.validation.team import run_validation_pipeline

CandidateValidator = Callable[
    [ValidationCandidate, date], Awaitable[ValidationRunResult]
]


async def run_validation_campaign(
    *,
    campaign_id: str,
    windows: CampaignWindows,
    discovery: DiscoveryResult,
    selection: StrategySelection | None,
    as_of_date: date,
    thesis_records: tuple[ThesisArtifactRecord, ...],
    strategy_records: tuple[ThesisStrategyRecord, ...],
    validation_candidates: tuple[ValidationCandidate, ...] = (),
    validate_candidate: CandidateValidator | None = None,
) -> ResearchCampaignResult:
    """Validate up to two selected candidates and return their summary payload.

    Candidates are always invoked sequentially in their frozen family order.
    The optional ``validate_candidate`` seam keeps ordinary tests offline while
    the production default delegates to ``run_validation_pipeline`` and
    compiles its complete report into a ``ValidationRunResult``.
    """
    _validate_campaign_handoff(
        campaign_id=campaign_id,
        discovery=discovery,
        selection=selection,
        validation_candidates=validation_candidates,
    )
    if windows != build_campaign_windows(as_of_date):
        raise ValueError("campaign windows must match the validation as_of_date")

    common = {
        "campaign_id": campaign_id,
        "windows": windows,
        "thesis_records": thesis_records,
        "strategy_records": strategy_records,
        "discovery": discovery,
        "selection": selection,
        "validation_candidates": validation_candidates,
    }
    if discovery.failure is not None:
        return ResearchCampaignResult(
            outcome=CampaignOutcome.DISCOVERY_INSUFFICIENT_EVIDENCE,
            limitations=(discovery.failure.message,),
            **common,
        )
    if not validation_candidates:
        return ResearchCampaignResult(
            outcome=CampaignOutcome.NO_ELIGIBLE_STRATEGIES,
            **common,
        )

    validate = validate_candidate or _run_candidate_validation
    validations: list[CandidateValidationResult] = []
    for candidate in validation_candidates:
        hypothesis_id = candidate.hypothesis.hypothesis_id
        await _emit_campaign_stage(
            "candidate_validation",
            "started",
            text=hypothesis_id,
        )
        try:
            result = await validate(candidate, as_of_date)
        except Exception:
            await _emit_campaign_stage(
                "candidate_validation",
                "failed",
                text=hypothesis_id,
            )
            raise
        await _emit_campaign_stage(
            "candidate_validation",
            "completed",
            text=hypothesis_id,
        )
        validations.append(
            CandidateValidationResult(
                hypothesis_id=hypothesis_id,
                result=result,
            )
        )

    return ResearchCampaignResult(
        outcome=CampaignOutcome.COMPLETED,
        candidate_validations=tuple(validations),
        **common,
    )


async def _run_candidate_validation(
    candidate: ValidationCandidate,
    as_of_date: date,
) -> ValidationRunResult:
    """Run one frozen baseline with its preregistered sensitivity variants."""
    review = await run_validation_pipeline(
        candidate.hypothesis,
        as_of_date=as_of_date,
        parameter_variants=candidate.parameter_variants,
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
    validation_candidates: tuple[ValidationCandidate, ...],
) -> None:
    """Validate the immutable selection-to-validation boundary before I/O."""
    if not campaign_id.strip():
        raise ValueError("campaign_id must be non-empty")
    if discovery.specification.campaign_id != campaign_id:
        raise ValueError("campaign_id must match the frozen discovery specification")
    if len(validation_candidates) > 2:
        raise ValueError("a validation campaign may contain at most two candidates")
    if discovery.failure is not None:
        if selection is not None or validation_candidates:
            raise ValueError("a failed discovery result cannot enter validation")
        return
    if selection is None:
        if validation_candidates:
            raise ValueError("validation candidates require a strategy selection")
        return

    validate_strategy_selection(selection, discovery)
    selected_ids = tuple(item.candidate_id for item in selection.selections)
    candidate_ids = tuple(item.hypothesis.hypothesis_id for item in validation_candidates)
    if candidate_ids != selected_ids:
        raise ValueError(
            "validation candidates must exactly match the ordered selected candidates"
        )
    for candidate in validation_candidates:
        lineage = candidate.discovery_lineage
        if (
            lineage.campaign_id != campaign_id
            or lineage.selected_candidate_id != candidate.hypothesis.hypothesis_id
        ):
            raise ValueError(
                "validation candidate lineage must match its campaign and baseline"
            )
async def _emit_campaign_stage(
    stage: str,
    status: str,
    *,
    text: str | None = None,
) -> None:
    """Emit Research-owned lifecycle events around sequential candidate runs."""
    detail = status if text is None else f"{status}; {text}"
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor="research_orchestrator",
            name=stage,
            text=detail,
        )
    )
