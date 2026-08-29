"""Offline coverage for deterministic discovery selection and handoff."""

from __future__ import annotations

import json
from datetime import date

import pytest

from agent_runtime.backtest.models import BacktestMetrics
from agent_runtime.workflow import agents
from agent_runtime.workflow.research import selection as research_selection
from agent_runtime.workflow.research.models import (
    CandidateThesis,
    DiscoveryCandidateResult,
    DiscoveryCandidateSpec,
    DiscoveryCandidateStatus,
    DiscoveryExperimentSpec,
    DiscoveryResult,
    DiscoveryRunSummary,
    SelectedStrategy,
    SelectionReason,
    StrategyFamilySpec,
    StrategyParameterSet,
    StrategySelection,
)
from agent_runtime.workflow.research.specification import freeze_strategy_family
from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    ExperimentFailure,
    MarketDataRequest,
    PortfolioSpec,
    ScalarParameter,
    SubperiodSpec,
)


MOMENTUM_CODE = """\
def generate_signals(data, parameters):
    return data["close"].pct_change(parameters["lookback"]).gt(0)
"""

VOLUME_CODE = """\
def generate_signals(data, parameters):
    return data["volume"].rolling(parameters["lookback"]).mean().gt(0)
"""


def _parameter(value: int) -> dict[str, ScalarParameter]:
    return {
        "lookback": ScalarParameter(
            value=value,
            description="Synthetic lookback.",
            unit="trading_days",
        )
    }


def _family(
    family_id: str,
    thesis_id: str,
    strategy_code: str,
) -> StrategyFamilySpec:
    return freeze_strategy_family(
        StrategyFamilySpec(
            family_id=family_id,
            thesis_id=thesis_id,
            rationale="A fixed, preflight-approved synthetic family.",
            universe=("AAA", "BBB"),
            benchmark="SPY",
            signal_description="A trailing OHLCV feature determines the signal.",
            entry_rule="Enter at the next open when the signal is true.",
            exit_rule="Exit at the next open when the signal is false.",
            holding_period="Hold while the signal remains true.",
            strategy_code=strategy_code,
            warmup_trading_days=20,
            max_positions=2,
            parameter_sets=tuple(
                StrategyParameterSet(
                    parameter_set_id=parameter_set_id,
                    parameters=_parameter(value),
                    rationale=f"Synthetic {parameter_set_id} setting.",
                )
                for parameter_set_id, value in zip(
                    ("low", "base", "high"), (10, 20, 30)
                )
            ),
            limitations=("Synthetic fixture only.",),
        )
    )


def _metrics(
    *,
    total_return_pct: float = 10.0,
    sharpe_ratio: float = 1.0,
    num_trades: int = 25,
    max_drawdown_pct: float = -12.0,
) -> BacktestMetrics:
    return BacktestMetrics(
        total_return_pct=total_return_pct,
        cagr_pct=total_return_pct,
        max_drawdown_pct=max_drawdown_pct,
        sharpe_ratio=sharpe_ratio,
        sortino_ratio=1.0,
        calmar_ratio=1.0,
        annualized_volatility_pct=10.0,
        downside_deviation_pct=5.0,
        worst_day_return_pct=-2.0,
        win_rate_pct=55.0,
        profit_factor=1.2,
        num_trades=num_trades,
        avg_holding_days=5.0,
    )


def _summary(run_id: str, **metrics) -> DiscoveryRunSummary:
    return DiscoveryRunSummary(run_id=run_id, metrics=_metrics(**metrics))


def _candidate_result(
    candidate_id: str,
    *,
    eligible: bool = True,
    completed: bool = True,
) -> DiscoveryCandidateResult:
    if not completed:
        return DiscoveryCandidateResult(
            candidate_id=candidate_id,
            status=DiscoveryCandidateStatus.FAILED,
            failure=ExperimentFailure(
                stage="execution",
                error_type="SyntheticFailure",
                message="Synthetic candidate failure.",
            ),
        )
    cost_return = 8.0 if eligible else -1.0
    sharpes = (0.5, 0.4, 0.3, -0.2) if eligible else (0.5, -0.4, -0.3, -0.2)
    return DiscoveryCandidateResult(
        candidate_id=candidate_id,
        status=DiscoveryCandidateStatus.COMPLETED,
        baseline=_summary(f"{candidate_id}:baseline"),
        cost_stress=_summary(
            f"{candidate_id}:cost",
            total_return_pct=cost_return,
        ),
        delay_stress=_summary(
            f"{candidate_id}:delay",
            total_return_pct=7.0,
        ),
        subperiods=tuple(
            _summary(
                f"{candidate_id}:subperiod:{index}",
                total_return_pct=1.0 if index < 3 else -0.5,
                sharpe_ratio=sharpe,
            )
            for index, sharpe in enumerate(sharpes)
        ),
    )


def _discovery(
    *,
    first_family_eligible: bool = True,
    second_family_eligible: bool = False,
    first_family_high_completed: bool = False,
) -> tuple[DiscoveryResult, tuple[StrategyFamilySpec, ...], tuple[CandidateThesis, ...]]:
    families = (
        _family("momentum", "thesis-momentum", MOMENTUM_CODE),
        _family("volume", "thesis-volume", VOLUME_CODE),
    )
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
    start = date(2020, 1, 1)
    specification = DiscoveryExperimentSpec(
        campaign_id="selection-synthetic",
        market_data=MarketDataRequest(
            test_start_date=start,
            test_end_date=date(2020, 12, 31),
            date_selection_rationale="Synthetic discovery window.",
            warmup_trading_days=20,
            auto_adjust=True,
            actions=False,
            repair=False,
            prepost=False,
        ),
        subperiods=(
            SubperiodSpec(
                subperiod_id="period-1",
                start_date=date(2020, 1, 1),
                end_date=date(2020, 3, 31),
                rationale="Synthetic consecutive period.",
            ),
            SubperiodSpec(
                subperiod_id="period-2",
                start_date=date(2020, 4, 1),
                end_date=date(2020, 6, 30),
                rationale="Synthetic consecutive period.",
            ),
            SubperiodSpec(
                subperiod_id="period-3",
                start_date=date(2020, 7, 1),
                end_date=date(2020, 9, 30),
                rationale="Synthetic consecutive period.",
            ),
            SubperiodSpec(
                subperiod_id="period-4",
                start_date=date(2020, 10, 1),
                end_date=date(2020, 12, 31),
                rationale="Synthetic consecutive period.",
            ),
        ),
        candidates=candidates,
        portfolio=PortfolioSpec(
            initial_capital=10_000,
            position_sizing="equal_weight",
            max_positions=2,
            fill_timing="next_day_open",
            transaction_cost_bps=10,
        ),
        cost_stress=CostVariantSpec(
            variant_id="cost_20bps",
            transaction_cost_bps=20,
            rationale="Synthetic cost stress.",
        ),
        delay_stress=DelayVariantSpec(
            variant_id="delay_1d",
            execution_delay_trading_days=1,
            rationale="Synthetic delay stress.",
        ),
    )
    results = tuple(
        _candidate_result(
            candidate.candidate_id,
            eligible=(
                (
                    candidate.parameter_set_id != "high"
                    and candidate.family_id == "momentum"
                    and first_family_eligible
                )
                or (
                    candidate.parameter_set_id != "high"
                    and candidate.family_id == "volume"
                    and second_family_eligible
                )
            ),
            completed=(
                candidate.family_id != "momentum"
                or candidate.parameter_set_id != "high"
                or first_family_high_completed
            ),
        )
        for candidate in candidates
    )
    theses = (
        CandidateThesis(
            thesis_id="thesis-momentum",
            claim="Momentum can be tested with daily OHLCV data.",
            mechanism="Synthetic trend mechanism.",
            rationale="Synthetic evidence.",
            supporting_evidence=("evidence-momentum",),
            falsification_criteria=("Synthetic failure condition.",),
        ),
        CandidateThesis(
            thesis_id="thesis-volume",
            claim="Volume can be tested with daily OHLCV data.",
            mechanism="Synthetic participation mechanism.",
            rationale="Synthetic evidence.",
            supporting_evidence=("evidence-volume",),
            falsification_criteria=("Synthetic failure condition.",),
        ),
    )
    return (
        DiscoveryResult(specification=specification, candidates=results),
        families,
        theses,
    )


def _selection(candidate_id: str, family_id: str, evidence_ref: str) -> StrategySelection:
    return StrategySelection(
        selections=(
            SelectedStrategy(
                candidate_id=candidate_id,
                family_id=family_id,
                reasons=(
                    SelectionReason(
                        text="The candidate is stable and cost resilient.",
                        evidence_refs=(evidence_ref,),
                    ),
                ),
            ),
        )
    )


def test_diagnostics_are_compact_citable_and_include_family_agreement():
    discovery, _, _ = _discovery()

    prepared = research_selection.add_selection_diagnostics(discovery)
    diagnostic = next(
        item for item in prepared.diagnostics if item.candidate_id == "momentum-low"
    )
    context = research_selection.build_strategy_selector_context(discovery)

    assert diagnostic.eligible is True
    assert diagnostic.positive_subperiod_count == 3
    assert diagnostic.worst_subperiod_sharpe_ratio == -0.2
    assert diagnostic.subperiod_sharpe_range == pytest.approx(0.7)
    assert diagnostic.strongest_subperiod_profit_share_pct == pytest.approx(10)
    assert diagnostic.cost_stress_degradation_pct == 2
    assert diagnostic.delay_stress_degradation_pct == 3
    assert diagnostic.family_configuration_agreement == pytest.approx(2 / 3)
    assert "diagnostics.momentum-low.maximum_drawdown_pct" in diagnostic.evidence_paths
    rendered = context.model_dump(mode="json")
    assert "strategy_code" not in rendered
    assert "parameters" not in rendered
    assert "equity_curve" not in rendered
    assert "trades" not in rendered


def test_selector_validation_requires_each_eligible_family_and_registered_paths():
    discovery, _, _ = _discovery()
    prepared = research_selection.add_selection_diagnostics(discovery)
    valid = _selection(
        "momentum-base",
        "momentum",
        "diagnostics.momentum-base.positive_subperiod_count",
    )

    assert research_selection.validate_strategy_selection(valid, prepared) == valid

    ineligible = _selection(
        "momentum-high",
        "momentum",
        "diagnostics.momentum-high.positive_subperiod_count",
    )
    with pytest.raises(ValueError, match="ineligible configuration"):
        research_selection.validate_strategy_selection(ineligible, prepared)

    unauthorized = _selection("momentum-base", "momentum", "not.registered")
    with pytest.raises(ValueError, match="unregistered discovery evidence"):
        research_selection.validate_strategy_selection(unauthorized, prepared)


async def test_strategy_selector_repairs_invalid_response_and_uses_tool_free_context(
    monkeypatch,
):
    discovery, _, _ = _discovery()
    invalid = _selection(
        "momentum-high",
        "momentum",
        "diagnostics.momentum-high.positive_subperiod_count",
    ).model_dump(mode="json")
    valid = _selection(
        "momentum-base",
        "momentum",
        "diagnostics.momentum-base.positive_subperiod_count",
    ).model_dump_json()
    responses = iter((json.dumps(invalid), valid))
    prompts: list[str] = []

    async def fake_run_agent(config, prompt):
        assert config.capabilities.enable_subagents is False
        assert config.capabilities.enabled_tools == []
        assert config.tools == []
        prompts.append(prompt)
        return next(responses)

    monkeypatch.setattr(agents, "run_agent", fake_run_agent)

    result = await research_selection.run_strategy_selector(discovery)

    assert result is not None
    assert result.selections[0].candidate_id == "momentum-base"
    assert len(prompts) == 2
    assert "previous final response was invalid" in prompts[1]
    assert "strategy_code" not in prompts[0]
    assert "equity_curve" not in prompts[0]


async def test_strategy_selector_short_circuits_when_no_family_is_eligible(monkeypatch):
    discovery, _, _ = _discovery(
        first_family_eligible=False,
        second_family_eligible=False,
    )

    async def should_not_run(*args, **kwargs):
        del args, kwargs
        raise AssertionError("selector must not run without an eligible family")

    monkeypatch.setattr(
        research_selection, "run_agent_with_response_model", should_not_run
    )

    assert await research_selection.run_strategy_selector(discovery) is None


def test_selected_baseline_builds_frozen_hypothesis_and_executed_variants_only():
    discovery, families, theses = _discovery(first_family_high_completed=True)
    prepared = research_selection.add_selection_diagnostics(discovery)
    selection = _selection(
        "momentum-base",
        "momentum",
        "diagnostics.momentum-base.cost_stress_degradation_pct",
    )

    finalists = research_selection.build_validation_candidates(
        selection,
        prepared,
        theses,
        families,
    )

    assert len(finalists) == 1
    finalist = finalists[0]
    assert finalist.hypothesis.hypothesis_id == "momentum-base"
    assert finalist.hypothesis.parameters["lookback"].value == 20
    assert tuple(variant.variant_id for variant in finalist.parameter_variants) == (
        "low",
        "high",
    )
    assert finalist.discovery_lineage.selected_candidate_id == "momentum-base"
    assert finalist.discovery_lineage.family_hash == families[0].family_hash

    incomplete_discovery, incomplete_families, incomplete_theses = _discovery()
    incomplete_finalist = research_selection.build_validation_candidates(
        selection,
        research_selection.add_selection_diagnostics(incomplete_discovery),
        incomplete_theses,
        incomplete_families,
    )[0]
    assert tuple(variant.variant_id for variant in incomplete_finalist.parameter_variants) == (
        "low",
    )


def test_two_eligible_families_require_two_family_ordered_selections():
    discovery, families, theses = _discovery(second_family_eligible=True)
    prepared = research_selection.add_selection_diagnostics(discovery)
    selection = StrategySelection(
        selections=(
            _selection(
                "momentum-base",
                "momentum",
                "diagnostics.momentum-base.positive_subperiod_count",
            ).selections[0],
            SelectedStrategy(
                candidate_id="volume-low",
                family_id="volume",
                reasons=(
                    SelectionReason(
                        text="The second family remains stable in discovery.",
                        evidence_refs=(
                            "diagnostics.volume-low.positive_subperiod_count",
                        ),
                    ),
                ),
            ),
        )
    )

    finalists = research_selection.build_validation_candidates(
        selection, prepared, theses, families
    )

    assert [item.hypothesis.hypothesis_id for item in finalists] == [
        "momentum-base",
        "volume-low",
    ]


def test_two_eligible_families_reject_reordered_selections():
    discovery, _, _ = _discovery(second_family_eligible=True)
    selection = StrategySelection(
        selections=(
            SelectedStrategy(
                candidate_id="volume-low",
                family_id="volume",
                reasons=(
                    SelectionReason(
                        text="The volume family remains stable in discovery.",
                        evidence_refs=(
                            "diagnostics.volume-low.positive_subperiod_count",
                        ),
                    ),
                ),
            ),
            _selection(
                "momentum-base",
                "momentum",
                "diagnostics.momentum-base.positive_subperiod_count",
            ).selections[0],
        )
    )

    with pytest.raises(ValueError, match="preserve discovery family order"):
        research_selection.validate_strategy_selection(selection, discovery)
