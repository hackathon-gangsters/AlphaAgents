"""Constrained investigator-facing wrappers for derived validation evidence."""

from __future__ import annotations

from typing import Literal

from agent_runtime.workflow.validation.calculations import (
    compare_execution_assumptions as compute_execution_assumption_comparison,
)
from agent_runtime.workflow.validation.calculations import (
    compare_parameter_variants as compute_parameter_variant_comparison,
)
from agent_runtime.workflow.validation.calculations import (
    compare_subperiods as compute_subperiod_comparison,
)
from agent_runtime.workflow.validation.calculations import (
    compute_attribution,
    compute_concentration,
    compute_drawdown_episodes,
    compute_liquidity_costs,
    compute_rolling_performance,
    compute_tail_metrics,
    compute_worst_periods,
)
from agent_runtime.workflow.validation.context import ValidationRunContext
from agent_runtime.workflow.validation.models import (
    AttributionAnalysis,
    ConcentrationAnalysis,
    ExecutionComparisonMetric,
    LiquidityCostAnalysis,
    SubperiodComparison,
    TailAnalysis,
    ToolEvidenceResult,
    VariantComparison,
    WorstPeriodAnalysis,
)

_ROLLING_WINDOWS = (21, 63, 126)
_WORST_PERIOD_WINDOWS = (5, 21, 63)
_MAX_DRAWDOWN_EPISODES = 10
_MAX_CONCENTRATION_ENTRIES = 10
_MAX_WORST_PERIODS = 10
_TAIL_CONFIDENCES = (0.90, 0.95, 0.99)
_EXECUTION_COMPARISON_METRICS = {
    "total_return_pct",
    "cagr_pct",
    "sharpe_ratio",
    "max_drawdown_pct",
    "annualized_volatility_pct",
}


class ValidationInvestigatorTools:
    """The ten Phase 3 tools bound to exactly one completed experiment.

    These wrappers deliberately expose no provider, backtest engine, raw input
    series, arbitrary code, or mutable result object to an investigator.
    """

    def __init__(self, context: ValidationRunContext) -> None:
        self._context = context

    def calculate_attribution(
        self,
        experiment_id: str,
        dimension: Literal["symbol"] = "symbol",
    ) -> ToolEvidenceResult:
        """Append or reuse realized baseline PnL attribution by symbol."""
        if dimension != "symbol":
            raise ValueError("dimension must be 'symbol'")
        result = self._context.get_completed_experiment(experiment_id)
        assert result.completed_runs is not None
        source_paths = ("completed_runs.baseline.trades",)
        analysis_id = self._context.derive_analysis_id(
            "attribution", {"dimension": dimension}, source_paths
        )
        analysis = self._context.append_attribution_analysis(
            compute_attribution(
                result.completed_runs.baseline.trades,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                dimension=dimension,
            )
        )
        return _tool_result(
            experiment_id,
            analysis,
            evidence_ref="performance.attribution.by_symbol",
            summary=_attribution_summary(analysis),
            preview=analysis.entries[:5],
        )

    def calculate_rolling_performance(
        self,
        experiment_id: str,
        window_days: Literal[21, 63, 126] = 63,
    ) -> ToolEvidenceResult:
        """Append or reuse rolling baseline performance for an allowed window."""
        if window_days not in _ROLLING_WINDOWS:
            raise ValueError(f"window_days must be one of {_ROLLING_WINDOWS}")
        result = self._context.get_completed_experiment(experiment_id)
        assert result.completed_runs is not None
        source_paths = ("completed_runs.baseline.daily_returns",)
        analysis_id = self._context.derive_analysis_id(
            "rolling_performance",
            {"window_days": window_days},
            source_paths,
        )
        analysis = self._context.append_rolling_analysis(
            compute_rolling_performance(
                result.completed_runs.baseline.daily_returns,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                window_days=window_days,
            )
        )
        return ToolEvidenceResult(
            experiment_id=experiment_id,
            analysis_id=analysis.analysis_id,
            evidence_ref=f"performance.rolling.window_{window_days}",
            parameters=analysis.parameters,
            summary=_rolling_summary(analysis),
            preview=analysis.points[:5],
        )

    def calculate_concentration(
        self, experiment_id: str, top_n: int = 5
    ) -> ToolEvidenceResult:
        """Append or reuse top-symbol concentration of absolute realized PnL."""
        if not 1 <= top_n <= _MAX_CONCENTRATION_ENTRIES:
            raise ValueError(
                f"top_n must be between 1 and {_MAX_CONCENTRATION_ENTRIES}"
            )
        result = self._context.get_completed_experiment(experiment_id)
        assert result.completed_runs is not None
        source_paths = ("completed_runs.baseline.trades",)
        analysis_id = self._context.derive_analysis_id(
            "concentration", {"top_n": top_n}, source_paths
        )
        analysis = self._context.append_concentration_analysis(
            compute_concentration(
                result.completed_runs.baseline.trades,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                top_n=top_n,
            )
        )
        return _tool_result(
            experiment_id,
            analysis,
            evidence_ref=f"performance.concentration.top_{top_n}",
            summary=_concentration_summary(analysis),
            preview=analysis.entries[:5],
        )

    def calculate_drawdown_episodes(
        self, experiment_id: str, top_n: int = 5
    ) -> ToolEvidenceResult:
        """Append or reuse the worst completed drawdown episodes."""
        if not 1 <= top_n <= _MAX_DRAWDOWN_EPISODES:
            raise ValueError(f"top_n must be between 1 and {_MAX_DRAWDOWN_EPISODES}")
        result = self._context.get_completed_experiment(experiment_id)
        assert result.evidence is not None
        source_paths = ("risk.drawdown_series",)
        analysis_id = self._context.derive_analysis_id(
            "drawdown_episodes", {"top_n": top_n}, source_paths
        )
        analysis = self._context.append_drawdown_analysis(
            compute_drawdown_episodes(
                result.evidence.risk.drawdown_series,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                top_n=top_n,
            )
        )
        return ToolEvidenceResult(
            experiment_id=experiment_id,
            analysis_id=analysis.analysis_id,
            evidence_ref=f"risk.drawdown_episodes.top_{top_n}",
            parameters=analysis.parameters,
            summary=_drawdown_summary(analysis),
            preview=analysis.episodes[:5],
        )

    def calculate_tail_metrics(
        self,
        experiment_id: str,
        confidence: Literal[0.9, 0.95, 0.99] = 0.95,
    ) -> ToolEvidenceResult:
        """Append or reuse historical baseline-return tail metrics."""
        if confidence not in _TAIL_CONFIDENCES:
            raise ValueError(f"confidence must be one of {_TAIL_CONFIDENCES}")
        result = self._context.get_completed_experiment(experiment_id)
        assert result.completed_runs is not None
        source_paths = ("completed_runs.baseline.daily_returns",)
        analysis_id = self._context.derive_analysis_id(
            "tail_metrics", {"confidence": confidence}, source_paths
        )
        analysis = self._context.append_tail_analysis(
            compute_tail_metrics(
                result.completed_runs.baseline.daily_returns,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                confidence=confidence,
            )
        )
        return _tool_result(
            experiment_id,
            analysis,
            evidence_ref=f"risk.tail.confidence_{int(confidence * 100)}",
            summary=_tail_summary(analysis),
            preview=(),
        )

    def calculate_worst_periods(
        self,
        experiment_id: str,
        window_days: Literal[5, 21, 63] = 21,
        top_n: int = 5,
    ) -> ToolEvidenceResult:
        """Append or reuse the worst completed rolling baseline periods."""
        if window_days not in _WORST_PERIOD_WINDOWS:
            raise ValueError(f"window_days must be one of {_WORST_PERIOD_WINDOWS}")
        if not 1 <= top_n <= _MAX_WORST_PERIODS:
            raise ValueError(f"top_n must be between 1 and {_MAX_WORST_PERIODS}")
        result = self._context.get_completed_experiment(experiment_id)
        assert result.completed_runs is not None
        source_paths = ("completed_runs.baseline.daily_returns",)
        parameters = {"window_days": window_days, "top_n": top_n}
        analysis_id = self._context.derive_analysis_id(
            "worst_periods", parameters, source_paths
        )
        analysis = self._context.append_worst_period_analysis(
            compute_worst_periods(
                result.completed_runs.baseline.daily_returns,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                window_days=window_days,
                top_n=top_n,
            )
        )
        return _tool_result(
            experiment_id,
            analysis,
            evidence_ref=f"risk.worst_periods.window_{window_days}.top_{top_n}",
            summary=_worst_periods_summary(analysis),
            preview=analysis.periods[:5],
        )

    def compare_parameter_variants(
        self,
        experiment_id: str,
        metric: ExecutionComparisonMetric = "total_return_pct",
    ) -> ToolEvidenceResult:
        """Compare only completed preregistered parameter variants."""
        _validate_comparison_metric(metric)
        result = self._context.get_completed_experiment(experiment_id)
        assert result.completed_runs is not None
        assert result.evidence is not None
        source_paths = (_baseline_metric_path(metric), "robustness.variants")
        analysis_id = self._context.derive_analysis_id(
            "parameter_variants", {"metric": metric}, source_paths
        )
        analysis = self._context.append_parameter_comparison(
            compute_parameter_variant_comparison(
                result.evidence.robustness.variants,
                baseline_metrics=result.completed_runs.baseline.metrics,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                metric=metric,
            )
        )
        return _tool_result(
            experiment_id,
            analysis,
            evidence_ref=f"robustness.parameter_comparison.{metric}",
            summary=_parameter_comparison_summary(analysis),
            preview=analysis.comparisons[:5],
        )

    def compare_subperiods(
        self,
        experiment_id: str,
        metric: ExecutionComparisonMetric = "sharpe_ratio",
    ) -> ToolEvidenceResult:
        """Compare only completed preregistered subperiod runs."""
        _validate_comparison_metric(metric)
        result = self._context.get_completed_experiment(experiment_id)
        assert result.evidence is not None
        source_paths = ("robustness.subperiods",)
        analysis_id = self._context.derive_analysis_id(
            "subperiods", {"metric": metric}, source_paths
        )
        analysis = self._context.append_subperiod_comparison(
            compute_subperiod_comparison(
                result.evidence.robustness.subperiods,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                metric=metric,
            )
        )
        return _tool_result(
            experiment_id,
            analysis,
            evidence_ref=f"robustness.subperiod_comparison.{metric}",
            summary=_subperiod_comparison_summary(analysis),
            preview=analysis.comparisons[:5],
        )

    def compare_execution_assumptions(
        self,
        experiment_id: str,
        metric: ExecutionComparisonMetric = "total_return_pct",
    ) -> ToolEvidenceResult:
        """Compare only preregistered execution reruns with the baseline."""
        _validate_comparison_metric(metric)
        result = self._context.get_completed_experiment(experiment_id)
        assert result.completed_runs is not None
        assert result.evidence is not None
        source_paths = (
            _baseline_metric_path(metric),
            "robustness.execution_assumptions",
        )
        analysis_id = self._context.derive_analysis_id(
            "execution_assumptions", {"metric": metric}, source_paths
        )
        analysis = self._context.append_execution_comparison(
            compute_execution_assumption_comparison(
                result.evidence.robustness.execution_assumptions,
                baseline_metrics=result.completed_runs.baseline.metrics,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
                metric=metric,
            )
        )
        return ToolEvidenceResult(
            experiment_id=experiment_id,
            analysis_id=analysis.analysis_id,
            evidence_ref=f"robustness.execution_comparison.{metric}",
            parameters=analysis.parameters,
            summary=_execution_summary(analysis),
            preview=analysis.comparisons[:5],
        )

    def summarize_liquidity_costs(self, experiment_id: str) -> ToolEvidenceResult:
        """Append or reuse modeled baseline spread and impact costs by symbol."""
        result = self._context.get_completed_experiment(experiment_id)
        assert result.completed_runs is not None
        source_paths = ("completed_runs.baseline.trades",)
        analysis_id = self._context.derive_analysis_id(
            "liquidity_costs", {"dimension": "symbol"}, source_paths
        )
        analysis = self._context.append_liquidity_cost_analysis(
            compute_liquidity_costs(
                result.completed_runs.baseline.trades,
                analysis_id=analysis_id,
                source_evidence_paths=source_paths,
            )
        )
        return _tool_result(
            experiment_id,
            analysis,
            evidence_ref="robustness.liquidity_costs.by_symbol",
            summary=_liquidity_cost_summary(analysis),
            preview=analysis.entries[:5],
        )


# Kept as a short ergonomic name for the later agent-team registration phase.
ValidationTools = ValidationInvestigatorTools


def _baseline_metric_path(metric: ExecutionComparisonMetric) -> str:
    if metric in {"total_return_pct", "cagr_pct", "sharpe_ratio"}:
        return f"performance.metrics.{metric}"
    return f"risk.metrics.{metric}"


def _validate_comparison_metric(metric: str) -> None:
    if metric not in _EXECUTION_COMPARISON_METRICS:
        raise ValueError(
            "metric must be one of " + ", ".join(sorted(_EXECUTION_COMPARISON_METRICS))
        )


def _tool_result(
    experiment_id: str,
    analysis,
    *,
    evidence_ref: str,
    summary: str,
    preview,
) -> ToolEvidenceResult:
    return ToolEvidenceResult(
        experiment_id=experiment_id,
        analysis_id=analysis.analysis_id,
        evidence_ref=evidence_ref,
        parameters=analysis.parameters,
        summary=summary,
        preview=preview,
    )


def _attribution_summary(analysis: AttributionAnalysis) -> str:
    if not analysis.entries:
        return "No realized baseline trades were available for attribution."
    leader = analysis.entries[0]
    return (
        f"Attributed ${analysis.total_net_pnl_amount:.2f} of realized net PnL across "
        f"{len(analysis.entries)} symbol(s); {leader.symbol} contributed "
        f"${leader.net_pnl_amount:.2f}."
    )


def _rolling_summary(analysis) -> str:
    if not analysis.points:
        return (
            f"No completed {analysis.window_days}-trading-day rolling windows were "
            "available."
        )
    cumulative_returns = [point.cumulative_return_pct for point in analysis.points]
    return (
        f"Computed {len(analysis.points)} rolling {analysis.window_days}-trading-day "
        f"windows; cumulative returns ranged from {min(cumulative_returns):.2f}% "
        f"to {max(cumulative_returns):.2f}%."
    )


def _concentration_summary(analysis: ConcentrationAnalysis) -> str:
    if not analysis.entries:
        return "No realized baseline trades were available for concentration analysis."
    return (
        f"The top {len(analysis.entries)} symbol(s) account for "
        f"{analysis.top_n_absolute_pnl_share_pct:.2f}% of absolute realized PnL."
    )


def _drawdown_summary(analysis) -> str:
    if not analysis.episodes:
        return "No below-peak drawdown episodes were detected."
    return (
        f"Detected {analysis.total_episode_count} drawdown episode(s); the worst was "
        f"{analysis.worst_drawdown_pct:.2f}% and the longest lasted "
        f"{analysis.longest_underwater_trading_days} trading day(s)."
    )


def _tail_summary(analysis: TailAnalysis) -> str:
    if not analysis.observation_count:
        return "No baseline daily returns were available for tail metrics."
    return (
        f"Historical {analysis.confidence:.0%} daily VaR was "
        f"{analysis.value_at_risk_return_pct:.2f}% and expected shortfall was "
        f"{analysis.expected_shortfall_return_pct:.2f}% across "
        f"{analysis.tail_observation_count} tail observation(s)."
    )


def _worst_periods_summary(analysis: WorstPeriodAnalysis) -> str:
    if not analysis.periods:
        return (
            f"No completed {analysis.window_days}-trading-day windows were available."
        )
    worst = analysis.periods[0]
    return (
        f"The worst {analysis.window_days}-trading-day period returned "
        f"{worst.cumulative_return_pct:.2f}% from {worst.start_date} to "
        f"{worst.end_date}."
    )


def _parameter_comparison_summary(analysis: VariantComparison) -> str:
    if not analysis.comparisons:
        return "No preregistered parameter variants were available."
    return (
        f"Compared {len(analysis.comparisons)} preregistered parameter variant(s) "
        f"against baseline {analysis.metric}."
    )


def _subperiod_comparison_summary(analysis: SubperiodComparison) -> str:
    if not analysis.comparisons:
        return "No preregistered subperiod runs were available."
    return (
        f"Compared {len(analysis.comparisons)} preregistered subperiod(s) for "
        f"{analysis.metric}; values ranged from {analysis.minimum_metric_value:.2f} "
        f"to {analysis.maximum_metric_value:.2f}."
    )


def _execution_summary(analysis) -> str:
    if not analysis.comparisons:
        return "No preregistered execution-assumption reruns were available."
    return (
        f"Compared {len(analysis.comparisons)} preregistered execution rerun(s) "
        f"against the baseline {analysis.metric}."
    )


def _liquidity_cost_summary(analysis: LiquidityCostAnalysis) -> str:
    if not analysis.fill_count:
        return "No modeled liquidity fills were available in the completed baseline."
    return (
        f"Modeled ${analysis.total_slippage_cost_amount:.2f} of spread and impact "
        f"across {analysis.fill_count} fill(s); weighted average execution drag was "
        f"{analysis.weighted_average_slippage_bps:.2f} bps."
    )
