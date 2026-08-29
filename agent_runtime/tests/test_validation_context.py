"""Phase 3 tests for derived validation calculations and job-local context."""

from __future__ import annotations

from datetime import date
from inspect import signature

import pytest

from agent_runtime.backtest import InMemoryHistoricalDataProvider
from agent_runtime.backtest.models import DrawdownPoint, ReturnPoint
from agent_runtime.tests.test_validation_experiment import (
    _bars,
    _liquidity_bars,
    _liquidity_spec,
    _spec,
)
from agent_runtime.workflow.validation.calculations import (
    compute_drawdown_episodes,
    compute_rolling_performance,
    compute_tail_metrics,
    compute_worst_periods,
)
from agent_runtime.workflow.validation.context import (
    ValidationRunContext,
    ValidationRunContextError,
    derive_analysis_id,
)
from agent_runtime.workflow.validation.experiment import ValidationExperimentRunner
from agent_runtime.workflow.validation.tools import ValidationInvestigatorTools


def _completed_result():
    return ValidationExperimentRunner(
        provider=InMemoryHistoricalDataProvider(_bars())
    ).run(_spec(experiment_id="phase-3-synthetic"))


def _completed_liquidity_result():
    return ValidationExperimentRunner(
        provider=InMemoryHistoricalDataProvider(_liquidity_bars())
    ).run(_liquidity_spec())


def test_rolling_performance_uses_sample_volatility_and_252_day_annualization():
    analysis = compute_rolling_performance(
        (
            ReturnPoint(date=date(2024, 1, 2), value=0.0),
            ReturnPoint(date=date(2024, 1, 3), value=0.01),
            ReturnPoint(date=date(2024, 1, 4), value=-0.01),
        ),
        analysis_id="a" * 64,
        source_evidence_paths=("completed_runs.baseline.daily_returns",),
        window_days=2,
    )

    assert [point.end_date for point in analysis.points] == [
        date(2024, 1, 3),
        date(2024, 1, 4),
    ]
    assert analysis.points[0].cumulative_return_pct == pytest.approx(1.0)
    assert analysis.points[0].annualized_volatility_pct == pytest.approx(11.22497216)
    assert analysis.points[0].sharpe_ratio == pytest.approx(11.22497216)


def test_drawdown_calculation_keeps_recovered_and_unrecovered_episode_semantics():
    analysis = compute_drawdown_episodes(
        (
            DrawdownPoint(date=date(2024, 1, 2), value=0.0),
            DrawdownPoint(date=date(2024, 1, 3), value=-0.10),
            DrawdownPoint(date=date(2024, 1, 4), value=-0.20),
            DrawdownPoint(date=date(2024, 1, 5), value=0.0),
            DrawdownPoint(date=date(2024, 1, 8), value=-0.05),
        ),
        analysis_id="b" * 64,
        source_evidence_paths=("risk.drawdown_series",),
        top_n=2,
    )

    assert analysis.total_episode_count == 2
    assert analysis.worst_drawdown_pct == -20.0
    recovered, unrecovered = analysis.episodes
    assert recovered.recovery_date == date(2024, 1, 5)
    assert recovered.recovery_trading_days == 2
    assert unrecovered.recovery_date is None
    assert unrecovered.recovery_trading_days is None


def test_tail_and_worst_period_calculations_use_completed_daily_returns_only():
    returns = (
        ReturnPoint(date=date(2024, 1, 2), value=0.01),
        ReturnPoint(date=date(2024, 1, 3), value=-0.10),
        ReturnPoint(date=date(2024, 1, 4), value=-0.02),
        ReturnPoint(date=date(2024, 1, 5), value=0.02),
    )
    tail = compute_tail_metrics(
        returns,
        analysis_id="c" * 64,
        source_evidence_paths=("completed_runs.baseline.daily_returns",),
        confidence=0.5,
    )
    worst_periods = compute_worst_periods(
        returns,
        analysis_id="d" * 64,
        source_evidence_paths=("completed_runs.baseline.daily_returns",),
        window_days=2,
        top_n=2,
    )

    assert tail.value_at_risk_return_pct == pytest.approx(-0.5)
    assert tail.expected_shortfall_return_pct == pytest.approx(-6.0)
    assert tail.tail_observation_count == 2
    assert worst_periods.periods[0].start_date == date(2024, 1, 3)
    assert worst_periods.periods[0].cumulative_return_pct == pytest.approx(-11.8)


def test_context_reuses_identical_tool_calls_without_mutating_core_evidence():
    completed = _completed_result()
    assert completed.evidence is not None
    context = ValidationRunContext(completed)
    tools = ValidationInvestigatorTools(context)

    attribution = tools.calculate_attribution(completed.experiment_id)
    first_rolling = tools.calculate_rolling_performance(completed.experiment_id, 21)
    second_rolling = tools.calculate_rolling_performance(completed.experiment_id, 21)
    concentration = tools.calculate_concentration(completed.experiment_id, top_n=2)
    drawdowns = tools.calculate_drawdown_episodes(completed.experiment_id, top_n=2)
    tail = tools.calculate_tail_metrics(completed.experiment_id)
    worst_periods = tools.calculate_worst_periods(
        completed.experiment_id, window_days=5, top_n=2
    )
    parameter_variants = tools.compare_parameter_variants(completed.experiment_id)
    subperiods = tools.compare_subperiods(completed.experiment_id)
    execution = tools.compare_execution_assumptions(completed.experiment_id)

    assert attribution.evidence_ref == "performance.attribution.by_symbol"
    assert first_rolling.analysis_id == second_rolling.analysis_id
    assert first_rolling.evidence_ref == "performance.rolling.window_21"
    assert concentration.evidence_ref == "performance.concentration.top_2"
    assert drawdowns.evidence_ref == "risk.drawdown_episodes.top_2"
    assert tail.evidence_ref == "risk.tail.confidence_95"
    assert worst_periods.evidence_ref == "risk.worst_periods.window_5.top_2"
    assert (
        parameter_variants.evidence_ref
        == "robustness.parameter_comparison.total_return_pct"
    )
    assert subperiods.evidence_ref == "robustness.subperiod_comparison.sharpe_ratio"
    assert execution.evidence_ref == "robustness.execution_comparison.total_return_pct"
    assert len(context.evidence.performance.attribution_analyses) == 1
    assert len(context.evidence.performance.rolling_analyses) == 1
    assert len(context.evidence.performance.concentration_analyses) == 1
    assert len(context.evidence.risk.drawdown_analyses) == 1
    assert len(context.evidence.risk.tail_analyses) == 1
    assert len(context.evidence.risk.worst_period_analyses) == 1
    assert len(context.evidence.robustness.parameter_comparisons) == 1
    assert len(context.evidence.robustness.subperiod_comparisons) == 1
    assert len(context.evidence.robustness.execution_comparisons) == 1
    assert context.evidence.performance.rolling_analyses[0].source_evidence_paths == (
        "completed_runs.baseline.daily_returns",
    )
    assert completed.evidence.performance.rolling_analyses == ()
    assert completed.evidence.performance.attribution_analyses == ()
    assert completed.evidence.performance.concentration_analyses == ()
    assert completed.evidence.risk.drawdown_analyses == ()
    assert completed.evidence.risk.tail_analyses == ()
    assert completed.evidence.risk.worst_period_analyses == ()
    assert completed.evidence.robustness.parameter_comparisons == ()
    assert completed.evidence.robustness.subperiod_comparisons == ()
    assert completed.evidence.robustness.execution_comparisons == ()
    assert type(context.result).model_validate_json(
        context.result.model_dump_json()
    ) == (context.result)


def test_liquidity_cost_tool_attributes_baseline_fills_and_reuses_its_analysis():
    completed = _completed_liquidity_result()
    context = ValidationRunContext(completed)
    tools = ValidationInvestigatorTools(context)

    first = tools.summarize_liquidity_costs(context.experiment_id)
    second = tools.summarize_liquidity_costs(context.experiment_id)
    comparison = tools.compare_execution_assumptions(context.experiment_id)

    assert first.analysis_id == second.analysis_id
    assert first.evidence_ref == "robustness.liquidity_costs.by_symbol"
    analysis = context.evidence.robustness.liquidity_cost_analyses[0]
    assert analysis.source_evidence_paths == ("completed_runs.baseline.trades",)
    assert analysis.fill_count == 4
    assert analysis.total_slippage_cost_amount == pytest.approx(
        analysis.total_spread_cost_amount + analysis.total_impact_cost_amount
    )
    assert analysis.weighted_average_slippage_bps > 0
    assert analysis.maximum_participation_rate > 0
    assert len(analysis.entries) == 2
    liquidity_comparison = next(
        point
        for point in context.evidence.robustness.execution_comparisons[0].comparisons
        if point.assumption == "daily_ohlcv_liquidity"
    )
    assert liquidity_comparison.variant_id == "liquidity_2x"
    assert liquidity_comparison.parameters[-2].value == 2.0
    assert comparison.evidence_ref == "robustness.execution_comparison.total_return_pct"


def test_context_rejects_unknown_experiment_and_incomplete_result():
    completed = _completed_result()
    context = ValidationRunContext(completed)

    with pytest.raises(ValidationRunContextError, match="requested experiment_id"):
        context.get_completed_experiment("another-experiment")

    insufficient = ValidationExperimentRunner(
        provider=InMemoryHistoricalDataProvider([])
    ).run(_spec(experiment_id="phase-3-insufficient"))
    with pytest.raises(ValidationRunContextError, match="completed validation"):
        ValidationRunContext(insufficient)


def test_derived_analysis_identity_is_canonical_and_bound_to_the_experiment():
    first = derive_analysis_id(
        calculation_name="rolling_performance",
        experiment_id="experiment-1",
        spec_hash="a" * 64,
        parameters={"window_days": 63, "flag": True},
        source_evidence_paths=("b.path", "a.path"),
    )
    reordered = derive_analysis_id(
        calculation_name="rolling_performance",
        experiment_id="experiment-1",
        spec_hash="a" * 64,
        parameters={"flag": True, "window_days": 63},
        source_evidence_paths=("a.path", "b.path"),
    )
    another_experiment = derive_analysis_id(
        calculation_name="rolling_performance",
        experiment_id="experiment-2",
        spec_hash="a" * 64,
        parameters={"flag": True, "window_days": 63},
        source_evidence_paths=("a.path", "b.path"),
    )

    assert first == reordered
    assert first != another_experiment


def test_wrappers_expose_only_constrained_parameters():
    tools = ValidationInvestigatorTools(ValidationRunContext(_completed_result()))
    attribution_parameters = signature(tools.calculate_attribution).parameters
    rolling_parameters = signature(tools.calculate_rolling_performance).parameters
    concentration_parameters = signature(tools.calculate_concentration).parameters
    drawdown_parameters = signature(tools.calculate_drawdown_episodes).parameters
    tail_parameters = signature(tools.calculate_tail_metrics).parameters
    worst_period_parameters = signature(tools.calculate_worst_periods).parameters
    parameter_comparison_parameters = signature(
        tools.compare_parameter_variants
    ).parameters
    subperiod_comparison_parameters = signature(tools.compare_subperiods).parameters
    execution_parameters = signature(tools.compare_execution_assumptions).parameters
    liquidity_cost_parameters = signature(tools.summarize_liquidity_costs).parameters

    assert tuple(attribution_parameters) == ("experiment_id", "dimension")
    assert tuple(rolling_parameters) == ("experiment_id", "window_days")
    assert tuple(concentration_parameters) == ("experiment_id", "top_n")
    assert tuple(drawdown_parameters) == ("experiment_id", "top_n")
    assert tuple(tail_parameters) == ("experiment_id", "confidence")
    assert tuple(worst_period_parameters) == ("experiment_id", "window_days", "top_n")
    assert tuple(parameter_comparison_parameters) == ("experiment_id", "metric")
    assert tuple(subperiod_comparison_parameters) == ("experiment_id", "metric")
    assert tuple(execution_parameters) == ("experiment_id", "metric")
    assert tuple(liquidity_cost_parameters) == ("experiment_id",)
    with pytest.raises(ValueError, match="dimension"):
        tools.calculate_attribution("phase-3-synthetic", "sector")
    with pytest.raises(ValueError, match="window_days"):
        tools.calculate_rolling_performance("phase-3-synthetic", 22)
    with pytest.raises(ValueError, match="top_n"):
        tools.calculate_concentration("phase-3-synthetic", 11)
    with pytest.raises(ValueError, match="top_n"):
        tools.calculate_drawdown_episodes("phase-3-synthetic", 11)
    with pytest.raises(ValueError, match="confidence"):
        tools.calculate_tail_metrics("phase-3-synthetic", 0.8)
    with pytest.raises(ValueError, match="window_days"):
        tools.calculate_worst_periods("phase-3-synthetic", 22)
    with pytest.raises(ValueError, match="metric"):
        tools.compare_parameter_variants("phase-3-synthetic", "profit_factor")
    with pytest.raises(ValueError, match="metric"):
        tools.compare_subperiods("phase-3-synthetic", "profit_factor")
    with pytest.raises(ValueError, match="metric"):
        tools.compare_execution_assumptions("phase-3-synthetic", "profit_factor")
