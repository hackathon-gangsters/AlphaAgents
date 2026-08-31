"""Runnable orchestration for one bounded Research campaign.

This module is the runtime-owned seam between the typed Research request and
the already-separated Thesis, Strategy, preflight, discovery, selection, and
Validation stages. It never gives an agent control of dates, data access,
experiment construction, or the final campaign summary.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable

from agent_runtime.backtest.models import ENGINE_VERSION
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.research.experiment import run_discovery_experiment
from agent_runtime.workflow.research.models import (
    CampaignOutcome,
    CampaignWindows,
    DiscoveryCandidateSpec,
    DiscoveryExperimentSpec,
    DiscoveryResult,
    ResearchCampaignResult,
    ResearchJobRequest,
    ResearchTeamInput,
    StrategyFamilySpec,
    StrategyPreflightReport,
    StrategyResearchResult,
    StrategySelection,
    ThesisResearchResult,
)
from agent_runtime.workflow.research.preflight import run_strategy_preflight
from agent_runtime.workflow.research.results import run_validation_campaign
from agent_runtime.workflow.research.selection import (
    add_selection_diagnostics,
    build_validation_candidates,
    run_strategy_selector,
)
from agent_runtime.workflow.research.specification import (
    build_campaign_windows,
    build_discovery_subperiods,
    validate_research_input,
)
from agent_runtime.workflow.research.team import (
    run_strategy_researcher,
    run_thesis_researcher,
)
from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    MarketDataRequest,
    PortfolioSpec,
)


ThesisResearcher = Callable[[ResearchTeamInput], Awaitable[ThesisResearchResult]]
StrategyResearcher = Callable[..., Awaitable[StrategyResearchResult]]
DiscoveryRunner = Callable[[DiscoveryExperimentSpec], DiscoveryResult]
StrategySelector = Callable[[DiscoveryResult], Awaitable[StrategySelection | None]]

_INITIAL_CAPITAL = 100_000
_BASELINE_COST_BPS = 10
_COST_STRESS_BPS = 20
_DELAY_STRESS_DAYS = 1


async def run_research_campaign(
    request: ResearchJobRequest,
    *,
    enforce_evidence_cutoff: bool = True,
    thesis_researcher: ThesisResearcher | None = None,
    strategy_researcher: StrategyResearcher | None = None,
    discovery_runner: DiscoveryRunner | None = None,
    strategy_selector: StrategySelector | None = None,
) -> ResearchCampaignResult:
    """Execute one typed Research campaign through its immutable boundaries.

    A job can stop at any evidence boundary with its one terminal campaign
    outcome.  Agent failures remain job failures (their typed-response repair
    budget is owned by the direct-agent helper); evidence insufficiency remains
    a successful, fully serializable campaign result.
    """
    windows = build_campaign_windows(request.as_of_date)
    if enforce_evidence_cutoff:
        validate_research_input(request.research_input, windows)
    campaign_id = build_research_campaign_id(request)
    thesis_runner = thesis_researcher or run_thesis_researcher
    if strategy_researcher is None:
        async def strategy_runner(research_input, thesis_result, **kwargs):
            return await run_strategy_researcher(
                research_input,
                thesis_result,
                benchmark=request.benchmark,
                **kwargs,
            )
    else:
        strategy_runner = strategy_researcher

    thesis_result = await thesis_runner(request.research_input)
    if thesis_result.status == "INSUFFICIENT_EVIDENCE":
        return await _complete_campaign(
            ResearchCampaignResult(
                outcome=CampaignOutcome.INSUFFICIENT_RESEARCH_EVIDENCE,
                campaign_id=campaign_id,
                windows=windows,
                theses=thesis_result.theses,
                limitations=_limitations(
                    thesis_result.limitations,
                    "Thesis research returned insufficient evidence.",
                ),
            )
        )

    strategy_result = _bind_runtime_benchmark(
        await strategy_runner(request.research_input, thesis_result),
        request.benchmark,
    )
    preflight = await run_strategy_preflight(
        request.research_input,
        thesis_result,
        strategy_result,
        strategy_researcher=_repair_strategy_researcher(
            strategy_runner, request.benchmark
        ),
    )
    frozen_families = preflight.accepted_families
    if not frozen_families:
        return await _complete_campaign(
            ResearchCampaignResult(
                outcome=CampaignOutcome.INSUFFICIENT_RESEARCH_EVIDENCE,
                campaign_id=campaign_id,
                windows=windows,
                theses=thesis_result.theses,
                strategy_families=strategy_result.families,
                limitations=_limitations(
                    _preflight_limitations(preflight),
                    "No strategy family passed deterministic preflight.",
                ),
            )
        )

    specification = await _build_discovery_specification(
        campaign_id, windows, frozen_families
    )
    discovery = await _run_discovery_with_traces(
        specification,
        discovery_runner or run_discovery_experiment,
    )
    common = {
        "campaign_id": campaign_id,
        "windows": windows,
        "theses": thesis_result.theses,
        "strategy_families": frozen_families,
        "discovery": discovery,
    }
    if discovery.failure is not None:
        return await _complete_campaign(
            ResearchCampaignResult(
                outcome=CampaignOutcome.DISCOVERY_INSUFFICIENT_EVIDENCE,
                limitations=(discovery.failure.message,),
                **common,
            )
        )

    selector = strategy_selector or run_strategy_selector
    selection = await selector(discovery)
    finalists = (
        build_validation_candidates(
            selection,
            discovery,
            thesis_result.theses,
            frozen_families,
        )
        if selection is not None
        else ()
    )
    campaign = await run_validation_campaign(
        selection=selection,
        finalists=finalists,
        as_of_date=request.as_of_date,
        **common,
    )
    return await _complete_campaign(campaign)


def build_research_campaign_id(request: ResearchJobRequest) -> str:
    """Return the stable job-input identity used by every downstream artifact."""
    canonical_request = json.dumps(
        request.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    digest = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    return f"research-{digest}"


def build_discovery_experiment_spec(
    campaign_id: str,
    windows: CampaignWindows,
    families: tuple[StrategyFamilySpec, ...],
) -> DiscoveryExperimentSpec:
    """Freeze the one older-data discovery specification after preflight only."""
    if not families:
        raise ValueError("discovery requires at least one preflight-approved family")
    if len(families) > 2:
        raise ValueError("a research campaign may contain at most two families")
    if any(family.family_hash is None for family in families):
        raise ValueError("discovery families require runtime-owned family hashes")

    candidates = tuple(
        DiscoveryCandidateSpec(
            candidate_id=f"{family.family_id}-{parameter_set.parameter_set_id}",
            family_id=family.family_id,
            family_hash=family.family_hash or "",
            thesis_id=family.thesis_id,
            parameter_set_id=parameter_set.parameter_set_id,
            universe=family.universe,
            benchmark=family.benchmark,
            parameters=parameter_set.parameters,
            strategy_code=family.strategy_code,
            warmup_trading_days=family.warmup_trading_days,
            max_positions=family.max_positions,
        )
        for family in families
        for parameter_set in family.parameter_sets
    )
    return DiscoveryExperimentSpec(
        campaign_id=campaign_id,
        market_data=MarketDataRequest(
            test_start_date=windows.discovery_start_date,
            test_end_date=windows.discovery_end_date,
            date_selection_rationale=(
                "Fixed eight complete calendar years immediately before the "
                "untouched validation window."
            ),
            warmup_trading_days=max(
                family.warmup_trading_days for family in families
            ),
            auto_adjust=True,
            actions=False,
            repair=False,
            prepost=False,
        ),
        subperiods=build_discovery_subperiods(windows),
        candidates=candidates,
        portfolio=PortfolioSpec(
            initial_capital=_INITIAL_CAPITAL,
            position_sizing="equal_weight",
            max_positions=max(family.max_positions for family in families),
            fill_timing="next_day_open",
            transaction_cost_bps=_BASELINE_COST_BPS,
        ),
        cost_stress=CostVariantSpec(
            variant_id="cost_20bps",
            transaction_cost_bps=_COST_STRESS_BPS,
            rationale="Fixed discovery transaction-cost stress.",
        ),
        delay_stress=DelayVariantSpec(
            variant_id="delay_1d",
            execution_delay_trading_days=_DELAY_STRESS_DAYS,
            rationale="Fixed discovery one-trading-day execution delay.",
        ),
        engine_version=ENGINE_VERSION,
    )


def _repair_strategy_researcher(
    strategy_researcher: StrategyResearcher,
    benchmark: str,
) -> Callable[..., Awaitable[StrategyResearchResult]]:
    """Adapt the normal Strategy Researcher to preflight's repair callback."""

    async def repair(research_input, thesis_result, repair_errors, previous_result):
        result = await strategy_researcher(
            research_input,
            thesis_result,
            preflight_errors=repair_errors,
            previous_result=previous_result,
        )
        return _bind_runtime_benchmark(result, benchmark)

    return repair


def _bind_runtime_benchmark(
    result: StrategyResearchResult,
    benchmark: str,
) -> StrategyResearchResult:
    """Ensure strategy-agent output cannot alter the frozen benchmark."""
    return result.model_copy(
        update={
            "families": tuple(
                family.model_copy(update={"benchmark": benchmark})
                for family in result.families
            )
        }
    )


async def _build_discovery_specification(
    campaign_id: str,
    windows: CampaignWindows,
    families: tuple[StrategyFamilySpec, ...],
) -> DiscoveryExperimentSpec:
    await _emit_stage("discovery_specification", "started")
    try:
        specification = build_discovery_experiment_spec(campaign_id, windows, families)
    except Exception:
        await _emit_stage("discovery_specification", "failed")
        raise
    await _emit_stage(
        "discovery_specification",
        "completed",
        text=(
            f"{specification.spec_hash}; symbols="
            + ",".join(
                tuple(
                    dict.fromkeys(
                        symbol
                        for candidate in specification.candidates
                        for symbol in (*candidate.universe, candidate.benchmark)
                    )
                )
            )
            + "; benchmarks="
            + ",".join(
                tuple(dict.fromkeys(candidate.benchmark for candidate in specification.candidates))
            )
        ),
    )
    return specification


async def _run_discovery_with_traces(
    specification: DiscoveryExperimentSpec,
    runner: DiscoveryRunner,
) -> DiscoveryResult:
    """Keep acquisition/execution visibility around the synchronous runner."""
    await _emit_stage("discovery_acquisition", "started")
    await _emit_stage("discovery_execution", "started")
    try:
        discovery = await asyncio.to_thread(runner, specification)
    except Exception:
        await _emit_stage("discovery_acquisition", "failed")
        await _emit_stage("discovery_execution", "failed")
        raise

    discovery = add_selection_diagnostics(discovery)
    failure = discovery.failure
    await trace_client.emit_artifact(
        "discovery_execution",
        discovery,
        artifact_kind="discovery_result",
        actor="research_orchestrator",
    )
    if failure is None:
        await _emit_stage("discovery_acquisition", "completed")
        await _emit_stage("discovery_execution", "completed")
    elif failure.stage == "acquisition":
        await _emit_stage("discovery_acquisition", "failed", text=failure.message)
        await _emit_stage("discovery_execution", "skipped")
    else:
        await _emit_stage("discovery_acquisition", "completed")
        await _emit_stage("discovery_execution", "failed", text=failure.message)
    return discovery


async def _complete_campaign(
    campaign: ResearchCampaignResult,
) -> ResearchCampaignResult:
    """Trace the one deterministic terminal gate for every campaign boundary."""
    await _emit_stage("final_gate", "started")
    await _emit_stage("final_gate", "completed", text=campaign.outcome.value)
    return campaign


def _preflight_limitations(report: StrategyPreflightReport) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            error
            for family in report.families
            for error in (
                *family.family_errors,
                *(error for configuration in family.configurations for error in configuration.errors),
            )
        )
    )


def _limitations(*groups: tuple[str, ...] | str) -> tuple[str, ...]:
    """Flatten nonblank limitation strings without violating frozen contracts."""
    values: list[str] = []
    for group in groups:
        if isinstance(group, str):
            source = (group,)
        else:
            source = group
        for value in source:
            if value and value not in values:
                values.append(value)
    return tuple(values)


async def _emit_stage(stage: str, status: str, *, text: str | None = None) -> None:
    detail = status if text is None else f"{status}; {text}"
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor="research_orchestrator",
            name=stage,
            text=detail,
        )
    )
