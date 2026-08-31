"""Direct typed agents for the bounded Research workflow.

This module deliberately contains only the two pre-discovery reasoning steps.
It does not register Research subagents with the legacy analyst team and gives
neither direct agent any tools. Deterministic preflight, discovery, selection,
and campaign routing are separate downstream workflow boundaries.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from typing import TypeVar

from agent_runtime.config import DIRECT_AGENT_TIMEOUT_SECONDS
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.agents import (
    build_direct_agent_config,
    run_agent_with_response_model,
)
from agent_runtime.workflow.backends import ReasoningEffort
from agent_runtime.workflow.research.models import (
    CandidateThesis,
    ResearchTeamInput,
    StrategyFamilySpec,
    StrategyResearchResult,
    ThesisResearchResult,
)
from agent_runtime.workflow.research.prompts import (
    STRATEGY_CODE_CONTRACT,
    STRATEGY_RESEARCHER_INSTRUCTIONS,
    THESIS_RESEARCHER_INSTRUCTIONS,
)

ResearchResultT = TypeVar("ResearchResultT")


async def run_thesis_researcher(
    research_input: ResearchTeamInput,
) -> ThesisResearchResult:
    """Produce two evidence-bound theses, or structured insufficient evidence.

    ``ResearchTeamInput`` has already validated that each analyst finding
    resolves to one supplied record.  The response validator repeats the
    narrower outbound authorization check so a model cannot cite an ID outside
    that closed input surface.
    """
    evidence_ids = frozenset(
        evidence.evidence_id for evidence in research_input.evidence
    )
    config = build_direct_agent_config(
        THESIS_RESEARCHER_INSTRUCTIONS,
        response_model=ThesisResearchResult,
        reasoning_effort=ReasoningEffort.LOW,
    )
    prompt = (
        "Return one ThesisResearchResult JSON object.\n\n"
        "## Validated research input\n"
        + _json_payload(research_input.model_dump(mode="json"))
    )

    def validate_response(result: ThesisResearchResult) -> ThesisResearchResult:
        _validate_thesis_evidence_references(result, evidence_ids)
        return result

    return await _run_research_agent(
        stage="thesis_researcher",
        config=config,
        prompt=prompt,
        response_model=ThesisResearchResult,
        response_validator=validate_response,
        timeout_seconds=DIRECT_AGENT_TIMEOUT_SECONDS,
    )


async def run_strategy_researcher(
    research_input: ResearchTeamInput,
    thesis_result: ThesisResearchResult,
    *,
    benchmark: str = "SPY",
    preflight_errors: tuple[str, ...] = (),
    previous_result: StrategyResearchResult | None = None,
) -> StrategyResearchResult:
    """Translate two completed theses into one OHLCV family per thesis.

    Only evidence explicitly cited by the theses enters the prompt.  This keeps
    the strategy-design input compact and prevents a model from treating an
    unrelated analyst record as an executable feature requirement.
    """
    if thesis_result.status != "COMPLETED":
        raise ValueError("strategy research requires a completed thesis result")

    thesis_ids = frozenset(thesis.thesis_id for thesis in thesis_result.theses)
    referenced_evidence_ids = _thesis_evidence_ids(thesis_result.theses)
    evidence_by_id = {item.evidence_id: item for item in research_input.evidence}
    missing_evidence = sorted(referenced_evidence_ids - set(evidence_by_id))
    if missing_evidence:
        raise ValueError(
            "thesis result references evidence unavailable to strategy research: "
            + ", ".join(missing_evidence)
        )

    referenced_evidence = tuple(
        evidence_by_id[evidence_id] for evidence_id in sorted(referenced_evidence_ids)
    )
    config = build_direct_agent_config(
        STRATEGY_RESEARCHER_INSTRUCTIONS,
        response_model=StrategyResearchResult,
        reasoning_effort=ReasoningEffort.LOW,
    )
    prompt = (
        "Return one StrategyResearchResult JSON object.\n\n"
        "## Runtime-owned benchmark\n"
        + _json_payload({"benchmark": benchmark})
        + "\nUse this exact benchmark in every family. The runtime will enforce it.\n\n"
        + "## Completed theses\n"
        + _json_payload(
            [thesis.model_dump(mode="json") for thesis in thesis_result.theses]
        )
        + "\n\n## Evidence authorized by those theses\n"
        + _json_payload(
            [evidence.model_dump(mode="json") for evidence in referenced_evidence]
        )
    )
    if preflight_errors:
        if previous_result is None:
            raise ValueError("preflight repair requires the previous strategy result")
        prompt += (
            "\n\n## Previous complete strategy result\n"
            + _json_payload(previous_result.model_dump(mode="json"))
            + "\n\n"
            + STRATEGY_CODE_CONTRACT
            + "\n\n## Deterministic preflight errors to repair\n"
            + _json_payload(list(preflight_errors))
            + "\nReturn a complete repaired StrategyResearchResult. Address only "
            "these deterministic preflight errors; do not add or infer market "
            "data, results, or new evidence."
        )

    def validate_response(result: StrategyResearchResult) -> StrategyResearchResult:
        _validate_strategy_result(result, thesis_ids)
        return result

    return await _run_research_agent(
        stage=(
            "strategy_researcher_repair" if preflight_errors else "strategy_researcher"
        ),
        config=config,
        prompt=prompt,
        response_model=StrategyResearchResult,
        response_validator=validate_response,
        timeout_seconds=DIRECT_AGENT_TIMEOUT_SECONDS,
    )


async def _run_research_agent(
    *,
    stage: str,
    config,
    prompt: str,
    response_model: type[ResearchResultT],
    response_validator,
    timeout_seconds: float | None = None,
) -> ResearchResultT:
    """Run one direct agent with lifecycle tracing around its repair budget."""
    await _emit_research_stage(stage, status="started")
    try:
        with trace_client.actor_scope(stage):
            invocation = run_agent_with_response_model(
                config,
                prompt,
                response_model,
                response_validator=response_validator,
            )
            result = (
                await invocation
                if timeout_seconds is None
                else await asyncio.wait_for(invocation, timeout=timeout_seconds)
            )
    except Exception:
        await _emit_research_stage(stage, status="failed")
        raise
    await trace_client.emit_artifact(
        stage,
        result,
        artifact_kind=(
            "thesis_research_result"
            if response_model is ThesisResearchResult
            else "strategy_research_result"
        ),
        actor=stage,
    )
    await _emit_research_stage(stage, status="completed")
    return result


def _validate_thesis_evidence_references(
    result: ThesisResearchResult,
    allowed_evidence_ids: frozenset[str],
) -> None:
    """Reject thesis evidence IDs that do not belong to the validated input."""
    referenced_ids = _thesis_evidence_ids(result.theses)
    unavailable = sorted(referenced_ids - allowed_evidence_ids)
    if unavailable:
        raise ValueError(
            "thesis result references evidence IDs absent from the research input: "
            + ", ".join(unavailable)
        )


def _validate_strategy_result(
    result: StrategyResearchResult,
    thesis_ids: frozenset[str],
) -> None:
    """Enforce the direct Thesis-to-Strategy boundary before preflight.

    Source safety, AST parameter checks, and dry-runs intentionally start in
    Stage 3.  Here we only validate identity and family-level design constraints
    that can be established without acquiring market data or executing code.
    """
    received_thesis_ids = frozenset(family.thesis_id for family in result.families)
    if received_thesis_ids != thesis_ids:
        missing = sorted(thesis_ids - received_thesis_ids)
        unexpected = sorted(received_thesis_ids - thesis_ids)
        details: list[str] = []
        if missing:
            details.append("missing thesis IDs: " + ", ".join(missing))
        if unexpected:
            details.append("unknown thesis IDs: " + ", ".join(unexpected))
        raise ValueError(
            "strategy result must contain exactly one family for each completed "
            "thesis (" + "; ".join(details) + ")"
        )

    supplied_hashes = [
        family.family_id for family in result.families if family.family_hash
    ]
    if supplied_hashes:
        raise ValueError(
            "family_hash is runtime-owned and must not be supplied by the Strategy "
            "Researcher: " + ", ".join(sorted(supplied_hashes))
        )

    duplicate_source_families = _duplicate_source_family_ids(result.families)
    if duplicate_source_families:
        raise ValueError(
            "strategy families must use distinct signal source code: "
            + ", ".join(duplicate_source_families)
        )


def _thesis_evidence_ids(theses: Iterable[CandidateThesis]) -> frozenset[str]:
    """Return the evidence IDs explicitly used for or against the supplied theses."""
    return frozenset(
        evidence_id
        for thesis in theses
        for evidence_id in (
            *thesis.supporting_evidence,
            *thesis.conflicting_evidence,
        )
    )


def _duplicate_source_family_ids(
    families: Iterable[StrategyFamilySpec],
) -> tuple[str, ...]:
    """Return stable labels for families that reuse a strategy implementation."""
    by_source: dict[str, list[str]] = {}
    for family in families:
        by_source.setdefault(family.strategy_code, []).append(family.family_id)
    duplicate_groups = [
        ", ".join(sorted(family_ids))
        for family_ids in by_source.values()
        if len(family_ids) > 1
    ]
    return tuple(sorted(duplicate_groups))


def _json_payload(value: object) -> str:
    """Serialize prompt artifacts without exposing Pydantic implementation data."""
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


async def _emit_research_stage(
    stage: str,
    *,
    status: str,
) -> None:
    """Emit a best-effort lifecycle trace for one direct research agent."""
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor=stage,
            name=stage,
            text=status,
        )
    )
