"""Deterministic discovery diagnostics and the bounded Strategy Selector.

The selector receives only metrics already persisted in ``DiscoveryResult``.
It cannot acquire data, see raw backtest series, run an experiment, or mutate
the frozen discovery specification.  Ordinary code computes eligibility and
    all citable diagnostics before one direct typed agent chooses a representative
    configuration for each eligible family.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.agents import (
    build_direct_agent_config,
    run_agent_with_response_model,
)
from agent_runtime.workflow.research.models import (
    CandidateThesis,
    DiscoveryCandidateResult,
    DiscoveryCandidateSpec,
    DiscoveryCandidateStatus,
    DiscoveryLineage,
    DiscoveryResult,
    SelectionDiagnostics,
    StrategyFamilySpec,
    StrategySelection,
    SelectionMethod,
    SelectedStrategy,
    SelectionReason,
    StrategySelectorCandidateContext,
    StrategySelectorContext,
    ValidationCandidate,
)
from agent_runtime.workflow.research.prompts import STRATEGY_SELECTOR_INSTRUCTIONS
from agent_runtime.workflow.validation.models import (
    FrozenHypothesis,
    ParameterVariantSpec,
)

_DIAGNOSTIC_FIELDS: tuple[str, ...] = (
    "positive_subperiod_count",
    "worst_subperiod_sharpe_ratio",
    "subperiod_sharpe_range",
    "strongest_subperiod_profit_share_pct",
    "cost_stress_total_return_pct",
    "cost_stress_degradation_pct",
    "delay_stress_degradation_pct",
    "maximum_drawdown_pct",
    "baseline_trade_count",
    "family_configuration_agreement",
)



def add_selection_diagnostics(discovery: DiscoveryResult) -> DiscoveryResult:
    """Return ``discovery`` with runtime-owned diagnostics for every candidate.

    Diagnostics are always recomputed from compact run summaries.  This makes
    the boundary safe for deserialized results and prevents callers from
    supplying a favourable eligibility flag or a fabricated evidence path.
    Failed or incomplete candidates are retained with deterministic zero-valued
    metrics and ``eligible=False`` so trial accounting remains complete.
    """
    by_candidate_id = {item.candidate_id: item for item in discovery.candidates}
    preliminary: dict[str, SelectionDiagnostics] = {}
    for candidate in discovery.specification.candidates:
        preliminary[candidate.candidate_id] = _candidate_diagnostics(
            candidate,
            by_candidate_id.get(candidate.candidate_id),
        )

    family_candidate_ids: dict[str, list[str]] = {}
    for candidate in discovery.specification.candidates:
        family_candidate_ids.setdefault(candidate.family_id, []).append(
            candidate.candidate_id
        )

    diagnostics = tuple(
        preliminary[candidate.candidate_id].model_copy(
            update={
                "family_configuration_agreement": _family_agreement(
                    candidate.family_id,
                    family_candidate_ids,
                    preliminary,
                )
            }
        )
        for candidate in discovery.specification.candidates
    )
    return discovery.model_copy(update={"diagnostics": diagnostics})


def build_strategy_selector_context(
    discovery: DiscoveryResult,
) -> StrategySelectorContext:
    """Build the only discovery payload authorized for the Strategy Selector."""
    prepared = add_selection_diagnostics(discovery)
    diagnostics_by_id = {item.candidate_id: item for item in prepared.diagnostics}
    results_by_id = {item.candidate_id: item for item in prepared.candidates}
    contexts: list[StrategySelectorCandidateContext] = []
    for candidate in prepared.specification.candidates:
        result = results_by_id.get(candidate.candidate_id)
        diagnostics = diagnostics_by_id[candidate.candidate_id]
        warnings, failures = _selector_messages(result)
        contexts.append(
            StrategySelectorCandidateContext(
                candidate_id=candidate.candidate_id,
                family_id=candidate.family_id,
                thesis_id=candidate.thesis_id,
                parameter_set_id=candidate.parameter_set_id,
                eligible=diagnostics.eligible,
                warnings=warnings,
                eligibility_failures=failures,
                diagnostics=diagnostics,
            )
        )
    return StrategySelectorContext(
        campaign_id=prepared.specification.campaign_id,
        discovery_spec_hash=_required_hash(
            prepared.specification.spec_hash, label="discovery specification"
        ),
        candidates=tuple(contexts),
    )


async def run_strategy_selector(
    discovery: DiscoveryResult,
) -> StrategySelection | None:
    """Ask one tool-free agent to choose one baseline per eligible family.

    ``None`` is the explicit no-eligible-strategy result.  It is returned before an
    agent is created when no family has an eligible baseline;
    later campaign orchestration maps that boundary to
    ``NO_ELIGIBLE_STRATEGIES``.
    """
    prepared = add_selection_diagnostics(discovery)
    context = build_strategy_selector_context(prepared)
    eligible = _eligible_candidates_by_family(prepared)
    if not eligible:
        await _emit_selection_stage(status="skipped")
        return None
    if len(eligible) <= 2:
        await _emit_selection_stage(status="skipped")
        return _automatic_selection(prepared, method=SelectionMethod.ALL_ELIGIBLE)

    config = build_direct_agent_config(
        STRATEGY_SELECTOR_INSTRUCTIONS,
        response_model=StrategySelection,
    )
    prompt = (
        "Return one StrategySelection JSON object.\n\n"
        "## Compact registered discovery context\n" + context.model_dump_json(indent=2)
    )

    def validate_response(selection: StrategySelection) -> StrategySelection:
        return validate_strategy_selection(selection, prepared)

    await _emit_selection_stage(status="started")
    try:
        selection = await run_agent_with_response_model(
            config,
            prompt,
            StrategySelection,
            response_validator=validate_response,
        )
    except Exception as error:
        await _emit_selection_stage(status="failed")
        return _automatic_selection(
            prepared,
            method=SelectionMethod.DETERMINISTIC_FALLBACK,
            fallback_reason=f"Selector unavailable or invalid: {error}",
        )
    await _emit_selection_stage(status="completed")
    return selection.model_copy(
        update={"method": SelectionMethod.AGENT, "fallback_reason": None}
    )


def validate_strategy_selection(
    selection: StrategySelection,
    discovery: DiscoveryResult,
) -> StrategySelection:
    """Authorize selector choices and references against frozen discovery facts."""
    prepared = add_selection_diagnostics(discovery)
    candidate_by_id = {
        candidate.candidate_id for candidate in prepared.specification.candidates
    }
    candidates = {
        candidate.candidate_id: candidate
        for candidate in prepared.specification.candidates
    }
    eligible_by_family = _eligible_candidates_by_family(prepared)
    expected_family_ids = tuple(eligible_by_family)
    received_family_ids = tuple(item.family_id for item in selection.selections)
    expected_count = min(2, len(expected_family_ids))
    if len(received_family_ids) != expected_count or any(
        family_id not in expected_family_ids for family_id in received_family_ids
    ):
        expected_family_id_set = set(expected_family_ids)
        received_family_id_set = set(received_family_ids)
        missing = sorted(expected_family_id_set - received_family_id_set)
        unexpected = sorted(received_family_id_set - expected_family_id_set)
        details: list[str] = []
        if missing:
            details.append("eligible families not selected: " + ", ".join(missing))
        if unexpected:
            details.append("ineligible selected families: " + ", ".join(unexpected))
        if not missing and not unexpected:
            details.append(
                "eligible families must preserve discovery family order: "
                + ", ".join(expected_family_ids)
            )
        raise ValueError(
            "selector must choose the configured number of eligible baseline families"
            + (" (" + "; ".join(details) + ")" if details else "")
        )
    if tuple(sorted(received_family_ids, key=expected_family_ids.index)) != received_family_ids:
        raise ValueError("eligible families must preserve discovery family order")

    registered_paths = {
        path
        for diagnostic in prepared.diagnostics
        for path in diagnostic.evidence_paths
    }
    for selected in selection.selections:
        if selected.candidate_id not in candidate_by_id:
            raise ValueError(
                "selector chose an unknown discovery candidate: "
                + selected.candidate_id
            )
        candidate = candidates[selected.candidate_id]
        if candidate.family_id != selected.family_id:
            raise ValueError(
                "selector family_id does not match candidate "
                f"{selected.candidate_id}: expected {candidate.family_id}"
            )
        eligible_ids = eligible_by_family.get(selected.family_id, frozenset())
        if selected.candidate_id not in eligible_ids:
            raise ValueError(
                "selector chose an ineligible configuration: " + selected.candidate_id
            )
        unauthorized = {
            reference
            for reason in selected.reasons
            for reference in reason.evidence_refs
            if reference not in registered_paths
        }
        if unauthorized:
            raise ValueError(
                "selector reason references unregistered discovery evidence: "
                + ", ".join(sorted(unauthorized))
            )
    return selection


def _automatic_selection(
    discovery: DiscoveryResult,
    *,
    method: SelectionMethod,
    fallback_reason: str | None = None,
) -> StrategySelection:
    """Select all eligible families or apply the documented stability fallback."""
    prepared = add_selection_diagnostics(discovery)
    eligible = _eligible_candidates_by_family(prepared)
    diagnostics = {item.candidate_id: item for item in prepared.diagnostics}
    ordered = list(eligible.items())
    if method is SelectionMethod.DETERMINISTIC_FALLBACK:
        order_index = {family_id: index for index, family_id in enumerate(eligible)}
        ordered.sort(
            key=lambda item: (
                -diagnostics[next(iter(item[1]))].positive_subperiod_count,
                -diagnostics[next(iter(item[1]))].worst_subperiod_sharpe_ratio,
                diagnostics[next(iter(item[1]))].subperiod_sharpe_range,
                diagnostics[next(iter(item[1]))].cost_stress_degradation_pct,
                diagnostics[next(iter(item[1]))].delay_stress_degradation_pct,
                -diagnostics[next(iter(item[1]))].maximum_drawdown_pct,
                order_index[item[0]],
            )
        )
    selections = tuple(
        SelectedStrategy(
            candidate_id=next(iter(candidate_ids)),
            family_id=family_id,
            reasons=(
                SelectionReason(
                    text=(
                        "Baseline passed deterministic discovery eligibility."
                        if method is SelectionMethod.ALL_ELIGIBLE
                        else "Selected by deterministic stability-first fallback."
                    ),
                    evidence_refs=diagnostics[next(iter(candidate_ids))].evidence_paths,
                ),
            ),
        )
        for family_id, candidate_ids in ordered[:2]
    )
    return StrategySelection(
        selections=selections,
        method=method,
        fallback_reason=fallback_reason,
    )


def build_validation_candidates(
    selection: StrategySelection,
    discovery: DiscoveryResult,
    theses: Iterable[CandidateThesis],
    strategy_families: Iterable[StrategyFamilySpec],
) -> tuple[ValidationCandidate, ...]:
    """Freeze selected discovery baselines and their executed family variants.

    The selected candidate is the permanent baseline.  Any other configuration
    from its family that completed discovery is attached only as a
    preregistered parameter sensitivity variant; neither its diagnostics nor
    its validation result can replace the baseline.
    """
    prepared = add_selection_diagnostics(discovery)
    validate_strategy_selection(selection, prepared)
    thesis_by_id = _unique_by_id(theses, "thesis_id", "thesis")
    family_by_id = _unique_by_id(strategy_families, "family_id", "strategy family")
    candidate_by_id = {
        candidate.candidate_id: candidate
        for candidate in prepared.specification.candidates
    }
    result_by_id = {item.candidate_id: item for item in prepared.candidates}

    validation_candidates: list[ValidationCandidate] = []
    for selected in selection.selections:
        candidate = candidate_by_id[selected.candidate_id]
        family = family_by_id.get(selected.family_id)
        if family is None:
            raise ValueError(
                "selected discovery family is unavailable for validation handoff: "
                + selected.family_id
            )
        _validate_candidate_family_identity(candidate, family)
        thesis = thesis_by_id.get(candidate.thesis_id)
        if thesis is None:
            raise ValueError(
                "selected discovery thesis is unavailable for validation handoff: "
                + candidate.thesis_id
            )
        if family.thesis_id != thesis.thesis_id:
            raise ValueError("selected family must retain its original thesis identity")

        hypothesis = FrozenHypothesis(
            hypothesis_id=candidate.candidate_id,
            hypothesis_version=1,
            thesis=thesis.claim,
            rationale=family.rationale,
            universe=candidate.universe,
            signal_description=family.signal_description,
            entry_rule=family.entry_rule,
            exit_rule=family.exit_rule,
            holding_period=family.holding_period,
            parameters=candidate.parameters,
            strategy_code=candidate.strategy_code,
            warmup_trading_days=candidate.warmup_trading_days,
            max_positions=candidate.max_positions,
            benchmark=candidate.benchmark,
            supporting_evidence=thesis.supporting_evidence,
        )
        validation_candidates.append(
            ValidationCandidate(
                hypothesis=hypothesis,
                parameter_variants=_parameter_variants_for_family(
                    selected_candidate=candidate,
                    family=family,
                    candidates=prepared.specification.candidates,
                    results_by_id=result_by_id,
                ),
                discovery_lineage=DiscoveryLineage(
                    campaign_id=prepared.specification.campaign_id,
                    discovery_spec_hash=_required_hash(
                        prepared.specification.spec_hash,
                        label="discovery specification",
                    ),
                    family_id=family.family_id,
                    family_hash=_required_hash(
                        family.family_hash,
                        label=f"strategy family {family.family_id}",
                    ),
                    selected_candidate_id=candidate.candidate_id,
                ),
            )
        )
    return tuple(validation_candidates)


def _candidate_diagnostics(
    candidate: DiscoveryCandidateSpec,
    result: DiscoveryCandidateResult | None,
) -> SelectionDiagnostics:
    evidence_paths = _diagnostic_paths(candidate.candidate_id)
    if not _has_required_runs(result):
        return SelectionDiagnostics(
            candidate_id=candidate.candidate_id,
            eligible=False,
            positive_subperiod_count=0,
            worst_subperiod_sharpe_ratio=0.0,
            subperiod_sharpe_range=0.0,
            strongest_subperiod_profit_share_pct=0.0,
            cost_stress_total_return_pct=0.0,
            cost_stress_degradation_pct=0.0,
            delay_stress_degradation_pct=0.0,
            maximum_drawdown_pct=0.0,
            baseline_trade_count=0,
            family_configuration_agreement=0.0,
            evidence_paths=evidence_paths,
        )

    assert result is not None
    assert result.baseline is not None
    assert result.cost_stress is not None
    assert result.delay_stress is not None
    baseline_return = _finite(
        result.baseline.metrics.total_return_pct, "baseline total return"
    )
    cost_return = _finite(
        result.cost_stress.metrics.total_return_pct, "cost-stress total return"
    )
    delay_return = _finite(
        result.delay_stress.metrics.total_return_pct, "delay-stress total return"
    )
    subperiod_sharpes = tuple(
        _finite(item.metrics.sharpe_ratio, "subperiod Sharpe ratio")
        for item in result.subperiods
    )
    subperiod_returns = tuple(
        _finite(item.metrics.total_return_pct, "subperiod total return")
        for item in result.subperiods
    )
    # Run summaries intentionally omit portfolio series and currency P&L. The
    # full-window return is therefore the compact denominator for measuring
    # how concentrated the observed profit was in the strongest subperiod.
    strongest_subperiod_return = max(0.0, max(subperiod_returns))
    strongest_profit_share = (
        strongest_subperiod_return / baseline_return * 100
        if baseline_return > 0
        else 0.0
    )
    positive_subperiod_count = sum(value > 0 for value in subperiod_sharpes)
    eligible = (
        result.baseline.metrics.num_trades >= 20
        and cost_return > 0
        and positive_subperiod_count >= 3
    )
    return SelectionDiagnostics(
        candidate_id=candidate.candidate_id,
        eligible=eligible,
        positive_subperiod_count=positive_subperiod_count,
        worst_subperiod_sharpe_ratio=min(subperiod_sharpes),
        subperiod_sharpe_range=max(subperiod_sharpes) - min(subperiod_sharpes),
        strongest_subperiod_profit_share_pct=strongest_profit_share,
        cost_stress_total_return_pct=cost_return,
        cost_stress_degradation_pct=baseline_return - cost_return,
        delay_stress_degradation_pct=baseline_return - delay_return,
        maximum_drawdown_pct=_finite(
            result.baseline.metrics.max_drawdown_pct, "baseline maximum drawdown"
        ),
        baseline_trade_count=result.baseline.metrics.num_trades,
        family_configuration_agreement=0.0,
        evidence_paths=evidence_paths,
    )


def _has_required_runs(result: DiscoveryCandidateResult | None) -> bool:
    return bool(
        result is not None
        and result.status is DiscoveryCandidateStatus.COMPLETED
        and result.baseline is not None
        and result.cost_stress is not None
        and result.delay_stress is not None
        and len(result.subperiods) == 4
    )


def _family_agreement(
    family_id: str,
    family_candidate_ids: dict[str, list[str]],
    diagnostics: dict[str, SelectionDiagnostics],
) -> float:
    candidate_ids = family_candidate_ids[family_id]
    return sum(diagnostics[item].eligible for item in candidate_ids) / len(
        candidate_ids
    )


def _diagnostic_paths(candidate_id: str) -> tuple[str, ...]:
    return tuple(f"diagnostics.{candidate_id}.{field}" for field in _DIAGNOSTIC_FIELDS)


def _selector_messages(
    result: DiscoveryCandidateResult | None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if result is None:
        return (), ("candidate did not produce a discovery result",)
    warnings = result.warnings
    if result.status is DiscoveryCandidateStatus.FAILED:
        message = (
            result.failure.message
            if result.failure is not None
            else "candidate discovery execution failed"
        )
        return warnings, ("candidate discovery execution failed: " + message,)
    if not _has_required_runs(result):
        return warnings, ("candidate did not complete all required discovery runs",)
    return warnings, _deterministic_eligibility_failures(result)


def _deterministic_eligibility_failures(
    result: DiscoveryCandidateResult,
) -> tuple[str, ...]:
    """Mirror the fixed discovery gates for a compact selector explanation."""
    assert result.baseline is not None
    assert result.cost_stress is not None
    failures: list[str] = []
    trade_count = result.baseline.metrics.num_trades
    if trade_count < 20:
        failures.append(
            "baseline completed trade count must be at least 20 "
            f"(observed {trade_count})"
        )
    cost_return = result.cost_stress.metrics.total_return_pct
    if cost_return <= 0:
        failures.append(
            "20 bps cost-stress total return must remain positive "
            f"(observed {cost_return:g}%)"
        )
    positive_subperiods = sum(
        item.metrics.sharpe_ratio > 0 for item in result.subperiods
    )
    if positive_subperiods < 3:
        failures.append(
            "at least three of four subperiod Sharpe ratios must be positive "
            f"(observed {positive_subperiods})"
        )
    return tuple(failures)


def _eligible_candidates_by_family(
    discovery: DiscoveryResult,
) -> dict[str, frozenset[str]]:
    diagnostics_by_id = {item.candidate_id: item for item in discovery.diagnostics}
    by_family: dict[str, frozenset[str]] = {}
    for candidate in discovery.specification.candidates:
        diagnostic = diagnostics_by_id.get(candidate.candidate_id)
        if (
            candidate.parameter_set_id == "baseline"
            and diagnostic is not None
            and diagnostic.eligible
        ):
            by_family[candidate.family_id] = frozenset((candidate.candidate_id,))
    return by_family


def _validate_candidate_family_identity(
    candidate: DiscoveryCandidateSpec,
    family: StrategyFamilySpec,
) -> None:
    family_hash = _required_hash(
        family.family_hash, label=f"strategy family {family.family_id}"
    )
    if candidate.family_id != family.family_id or candidate.family_hash != family_hash:
        raise ValueError("selected candidate does not belong to the supplied family")
    if candidate.thesis_id != family.thesis_id:
        raise ValueError("selected candidate does not retain the family thesis ID")
    parameter_sets = {
        parameter_set.parameter_set_id: parameter_set
        for parameter_set in (family.baseline, *family.sensitivity_variants)
    }
    expected_parameters = parameter_sets[candidate.parameter_set_id].parameters
    if candidate.parameters != expected_parameters:
        raise ValueError("selected candidate parameters do not match its frozen family")
    if (
        candidate.universe != family.universe
        or candidate.benchmark != family.benchmark
        or candidate.strategy_code != family.strategy_code
        or candidate.warmup_trading_days != family.warmup_trading_days
        or candidate.max_positions != family.max_positions
    ):
        raise ValueError(
            "selected candidate executable identity differs from its family"
        )


def _parameter_variants_for_family(
    *,
    selected_candidate: DiscoveryCandidateSpec,
    family: StrategyFamilySpec,
    candidates: Iterable[DiscoveryCandidateSpec],
    results_by_id: dict[str, DiscoveryCandidateResult],
) -> tuple[ParameterVariantSpec, ...]:
    candidate_by_parameter_set = {
        candidate.parameter_set_id: candidate
        for candidate in candidates
        if candidate.family_id == family.family_id
    }
    rationale_by_parameter_set = {
        parameter_set.parameter_set_id: parameter_set.rationale
        for parameter_set in family.sensitivity_variants
    }
    variants: list[ParameterVariantSpec] = []
    for parameter_set_id in rationale_by_parameter_set:
        candidate = candidate_by_parameter_set.get(parameter_set_id)
        if (
            candidate is None
            or candidate.candidate_id == selected_candidate.candidate_id
        ):
            continue
        result = results_by_id.get(candidate.candidate_id)
        if result is None or result.status is not DiscoveryCandidateStatus.COMPLETED:
            continue
        _validate_candidate_family_identity(candidate, family)
        variants.append(
            ParameterVariantSpec(
                variant_id=parameter_set_id,
                parameters=candidate.parameters,
                rationale=(
                    "Preregistered discovery parameter setting "
                    f"{parameter_set_id}: {rationale_by_parameter_set[parameter_set_id]}"
                ),
            )
        )
    return tuple(variants)


def _unique_by_id(
    items: Iterable[object], attribute: str, label: str
) -> dict[str, object]:
    result: dict[str, object] = {}
    for item in items:
        identifier = getattr(item, attribute)
        if identifier in result:
            raise ValueError(f"{label} IDs must be unique: {identifier}")
        result[identifier] = item
    return result


def _required_hash(value: str | None, *, label: str) -> str:
    if value is None:
        raise ValueError(f"{label} must have a runtime-owned hash")
    return value


def _finite(value: float, label: str) -> float:
    if not math.isfinite(value):
        raise ValueError(f"{label} must be finite for selector diagnostics")
    return value


async def _emit_selection_stage(*, status: str) -> None:
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor="strategy_selector",
            name="strategy_selector",
            text=status,
        )
    )
