"""Compact, role-specific investigator contexts for validation evidence."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Literal, TypeVar

from pydantic import Field

from agent_runtime.backtest.models import DrawdownPoint, LiquidityModelSpec
from agent_runtime.workflow.validation.models import (
    AnalysisParameter,
    AttributionEntry,
    ConcentrationEntry,
    DrawdownEpisode,
    ExecutionAssumptionResult,
    ExecutionComparisonPoint,
    ExperimentSummary,
    FrozenValidationModel,
    LiquidityCostEntry,
    PerformanceMetrics,
    ReturnComparisonPoint,
    RiskMetrics,
    RollingPerformancePoint,
    SubperiodComparisonPoint,
    SubperiodResult,
    TailAnalysis,
    VariantComparisonPoint,
    VariantResult,
    WorstPeriod,
)
from agent_runtime.workflow.validation.references import (
    EvidenceSource,
    allowed_evidence_references,
    resolve_completed_evidence,
)

_PREVIEW_SIZE = 5
_Point = TypeVar("_Point")


class CompactCumulativeReturns(FrozenValidationModel):
    """A bounded summary of strategy and benchmark cumulative-return paths."""

    evidence_path: Literal["performance.cumulative_returns"]
    row_count: int = Field(ge=0)
    start_date: date | None = None
    end_date: date | None = None
    strategy_min_return_pct: float | None = None
    strategy_max_return_pct: float | None = None
    benchmark_min_return_pct: float | None = None
    benchmark_max_return_pct: float | None = None
    preview: tuple[ReturnComparisonPoint, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactDrawdownSeries(FrozenValidationModel):
    """A bounded summary of the completed baseline drawdown path."""

    evidence_path: Literal["risk.drawdown_series"]
    row_count: int = Field(ge=0)
    start_date: date | None = None
    end_date: date | None = None
    minimum_drawdown_pct: float | None = None
    maximum_drawdown_pct: float | None = None
    preview: tuple[DrawdownPoint, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactDerivedAnalysis(FrozenValidationModel):
    """Shared provenance for a bounded representation of derived evidence."""

    evidence_path: str = Field(min_length=1)
    analysis_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    parameters: tuple[AnalysisParameter, ...] = Field(min_length=1)
    source_evidence_paths: tuple[str, ...] = Field(min_length=1)


class CompactAttributionAnalysis(CompactDerivedAnalysis):
    dimension: Literal["symbol"]
    total_net_pnl_amount: float
    entry_count: int = Field(ge=0)
    preview: tuple[AttributionEntry, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactRollingPerformanceAnalysis(CompactDerivedAnalysis):
    window_days: int = Field(ge=2)
    row_count: int = Field(ge=0)
    start_date: date | None = None
    end_date: date | None = None
    minimum_cumulative_return_pct: float | None = None
    maximum_cumulative_return_pct: float | None = None
    minimum_annualized_volatility_pct: float | None = None
    maximum_annualized_volatility_pct: float | None = None
    minimum_sharpe_ratio: float | None = None
    maximum_sharpe_ratio: float | None = None
    preview: tuple[RollingPerformancePoint, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactConcentrationAnalysis(CompactDerivedAnalysis):
    top_n: int = Field(gt=0)
    total_absolute_pnl_amount: float = Field(ge=0)
    top_n_absolute_pnl_share_pct: float = Field(ge=0, le=100)
    entry_count: int = Field(ge=0)
    preview: tuple[ConcentrationEntry, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactDrawdownEpisodeAnalysis(CompactDerivedAnalysis):
    top_n: int = Field(gt=0)
    total_episode_count: int = Field(ge=0)
    worst_drawdown_pct: float = Field(le=0)
    longest_underwater_trading_days: int = Field(ge=0)
    episode_count: int = Field(ge=0)
    preview: tuple[DrawdownEpisode, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactTailAnalysis(CompactDerivedAnalysis):
    confidence: float = Field(gt=0, lt=1)
    observation_count: int = Field(ge=0)
    tail_observation_count: int = Field(ge=0)
    value_at_risk_return_pct: float
    expected_shortfall_return_pct: float


class CompactWorstPeriodAnalysis(CompactDerivedAnalysis):
    window_days: int = Field(ge=2)
    top_n: int = Field(gt=0)
    period_count: int = Field(ge=0)
    start_date: date | None = None
    end_date: date | None = None
    minimum_cumulative_return_pct: float | None = None
    maximum_cumulative_return_pct: float | None = None
    preview: tuple[WorstPeriod, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactVariantComparison(CompactDerivedAnalysis):
    metric: str = Field(min_length=1)
    comparison_count: int = Field(ge=0)
    minimum_delta_from_baseline: float | None = None
    maximum_delta_from_baseline: float | None = None
    preview: tuple[VariantComparisonPoint, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactSubperiodComparison(CompactDerivedAnalysis):
    metric: str = Field(min_length=1)
    mean_metric_value: float
    minimum_metric_value: float
    maximum_metric_value: float
    comparison_count: int = Field(ge=0)
    preview: tuple[SubperiodComparisonPoint, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactExecutionComparison(CompactDerivedAnalysis):
    metric: str = Field(min_length=1)
    comparison_count: int = Field(ge=0)
    minimum_delta_from_baseline: float | None = None
    maximum_delta_from_baseline: float | None = None
    preview: tuple[ExecutionComparisonPoint, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactLiquidityCostAnalysis(CompactDerivedAnalysis):
    total_spread_cost_amount: float = Field(ge=0)
    total_impact_cost_amount: float = Field(ge=0)
    total_slippage_cost_amount: float = Field(ge=0)
    weighted_average_slippage_bps: float = Field(ge=0)
    maximum_participation_rate: float = Field(ge=0, le=1)
    fill_count: int = Field(ge=0)
    preview: tuple[LiquidityCostEntry, ...] = Field(max_length=_PREVIEW_SIZE)


class CompactPerformanceEvidence(FrozenValidationModel):
    """All reportable performance scalars plus bounded long-series summaries."""

    metrics: PerformanceMetrics
    cumulative_returns: CompactCumulativeReturns
    attribution_analyses: tuple[CompactAttributionAnalysis, ...] = ()
    rolling_analyses: tuple[CompactRollingPerformanceAnalysis, ...] = ()
    concentration_analyses: tuple[CompactConcentrationAnalysis, ...] = ()


class CompactRiskEvidence(FrozenValidationModel):
    """All reportable risk scalars plus bounded drawdown-derived evidence."""

    metrics: RiskMetrics
    drawdown_series: CompactDrawdownSeries
    drawdown_analyses: tuple[CompactDrawdownEpisodeAnalysis, ...] = ()
    tail_analyses: tuple[CompactTailAnalysis, ...] = ()
    worst_period_analyses: tuple[CompactWorstPeriodAnalysis, ...] = ()


class CompactRobustnessEvidence(FrozenValidationModel):
    """Preregistered scalar outcomes and bounded derived-comparison previews."""

    variants: tuple[VariantResult, ...] = ()
    subperiods: tuple[SubperiodResult, ...] = ()
    baseline_liquidity_model: LiquidityModelSpec | None = None
    execution_assumptions: tuple[ExecutionAssumptionResult, ...] = ()
    parameter_comparisons: tuple[CompactVariantComparison, ...] = ()
    subperiod_comparisons: tuple[CompactSubperiodComparison, ...] = ()
    execution_comparisons: tuple[CompactExecutionComparison, ...] = ()
    liquidity_cost_analyses: tuple[CompactLiquidityCostAnalysis, ...] = ()


class PerformanceInvestigatorContext(FrozenValidationModel):
    """The complete, compact prompt payload for the performance investigator."""

    experiment: ExperimentSummary
    performance: CompactPerformanceEvidence
    allowed_evidence_refs: tuple[str, ...] = Field(min_length=1)


class RiskInvestigatorContext(FrozenValidationModel):
    """The complete, compact prompt payload for the risk investigator."""

    experiment: ExperimentSummary
    risk: CompactRiskEvidence
    allowed_evidence_refs: tuple[str, ...] = Field(min_length=1)


class RobustnessInvestigatorContext(FrozenValidationModel):
    """The complete, compact prompt payload for the robustness investigator."""

    experiment: ExperimentSummary
    robustness: CompactRobustnessEvidence
    allowed_evidence_refs: tuple[str, ...] = Field(min_length=1)


def build_performance_context(
    source: EvidenceSource,
    *,
    experiment_id: str | None = None,
) -> PerformanceInvestigatorContext:
    """Build a performance-only context without an equity or return series."""

    evidence = resolve_completed_evidence(source, experiment_id=experiment_id)
    performance = evidence.performance
    return PerformanceInvestigatorContext(
        experiment=evidence.experiment,
        performance=CompactPerformanceEvidence(
            metrics=performance.metrics,
            cumulative_returns=_compact_cumulative_returns(
                performance.cumulative_returns
            ),
            attribution_analyses=tuple(
                _compact_attribution(analysis)
                for analysis in performance.attribution_analyses
            ),
            rolling_analyses=tuple(
                _compact_rolling(analysis) for analysis in performance.rolling_analyses
            ),
            concentration_analyses=tuple(
                _compact_concentration(analysis)
                for analysis in performance.concentration_analyses
            ),
        ),
        allowed_evidence_refs=tuple(
            sorted(
                allowed_evidence_references(
                    source,
                    investigator="performance",
                    experiment_id=experiment_id,
                )
            )
        ),
    )


def build_risk_context(
    source: EvidenceSource,
    *,
    experiment_id: str | None = None,
) -> RiskInvestigatorContext:
    """Build a risk-only context without a full drawdown series."""

    evidence = resolve_completed_evidence(source, experiment_id=experiment_id)
    risk = evidence.risk
    return RiskInvestigatorContext(
        experiment=evidence.experiment,
        risk=CompactRiskEvidence(
            metrics=risk.metrics,
            drawdown_series=_compact_drawdown_series(risk.drawdown_series),
            drawdown_analyses=tuple(
                _compact_drawdown_analysis(analysis)
                for analysis in risk.drawdown_analyses
            ),
            tail_analyses=tuple(
                _compact_tail(analysis) for analysis in risk.tail_analyses
            ),
            worst_period_analyses=tuple(
                _compact_worst_periods(analysis)
                for analysis in risk.worst_period_analyses
            ),
        ),
        allowed_evidence_refs=tuple(
            sorted(
                allowed_evidence_references(
                    source,
                    investigator="risk",
                    experiment_id=experiment_id,
                )
            )
        ),
    )


def build_robustness_context(
    source: EvidenceSource,
    *,
    experiment_id: str | None = None,
) -> RobustnessInvestigatorContext:
    """Build a robustness-only context from preregistered outcomes."""

    evidence = resolve_completed_evidence(source, experiment_id=experiment_id)
    robustness = evidence.robustness
    return RobustnessInvestigatorContext(
        experiment=evidence.experiment,
        robustness=CompactRobustnessEvidence(
            variants=robustness.variants,
            subperiods=robustness.subperiods,
            baseline_liquidity_model=robustness.baseline_liquidity_model,
            execution_assumptions=robustness.execution_assumptions,
            parameter_comparisons=tuple(
                _compact_variant_comparison(analysis)
                for analysis in robustness.parameter_comparisons
            ),
            subperiod_comparisons=tuple(
                _compact_subperiod_comparison(analysis)
                for analysis in robustness.subperiod_comparisons
            ),
            execution_comparisons=tuple(
                _compact_execution_comparison(analysis)
                for analysis in robustness.execution_comparisons
            ),
            liquidity_cost_analyses=tuple(
                _compact_liquidity_costs(analysis)
                for analysis in robustness.liquidity_cost_analyses
            ),
        ),
        allowed_evidence_refs=tuple(
            sorted(
                allowed_evidence_references(
                    source,
                    investigator="robustness",
                    experiment_id=experiment_id,
                )
            )
        ),
    )


def _compact_cumulative_returns(
    points: tuple[ReturnComparisonPoint, ...],
) -> CompactCumulativeReturns:
    return CompactCumulativeReturns(
        evidence_path="performance.cumulative_returns",
        row_count=len(points),
        start_date=_start_date(points),
        end_date=_end_date(points),
        strategy_min_return_pct=_minimum(
            points, lambda point: point.strategy_cumulative_return_pct
        ),
        strategy_max_return_pct=_maximum(
            points, lambda point: point.strategy_cumulative_return_pct
        ),
        benchmark_min_return_pct=_minimum(
            points, lambda point: point.benchmark_cumulative_return_pct
        ),
        benchmark_max_return_pct=_maximum(
            points, lambda point: point.benchmark_cumulative_return_pct
        ),
        preview=_preview(points),
    )


def _compact_drawdown_series(
    points: tuple[DrawdownPoint, ...],
) -> CompactDrawdownSeries:
    return CompactDrawdownSeries(
        evidence_path="risk.drawdown_series",
        row_count=len(points),
        start_date=_start_date(points),
        end_date=_end_date(points),
        minimum_drawdown_pct=_minimum(points, lambda point: point.value * 100),
        maximum_drawdown_pct=_maximum(points, lambda point: point.value * 100),
        preview=_preview(points),
    )


def _compact_attribution(analysis) -> CompactAttributionAnalysis:
    return CompactAttributionAnalysis(
        evidence_path=f"performance.attribution.{analysis.dimension}",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        dimension=analysis.dimension,
        total_net_pnl_amount=analysis.total_net_pnl_amount,
        entry_count=len(analysis.entries),
        preview=_preview(analysis.entries),
    )


def _compact_rolling(analysis) -> CompactRollingPerformanceAnalysis:
    points = analysis.points
    return CompactRollingPerformanceAnalysis(
        evidence_path=f"performance.rolling.window_{analysis.window_days}",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        window_days=analysis.window_days,
        row_count=len(points),
        start_date=_start_date(points, date_attribute="end_date"),
        end_date=_end_date(points, date_attribute="end_date"),
        minimum_cumulative_return_pct=_minimum(
            points, lambda point: point.cumulative_return_pct
        ),
        maximum_cumulative_return_pct=_maximum(
            points, lambda point: point.cumulative_return_pct
        ),
        minimum_annualized_volatility_pct=_minimum(
            points, lambda point: point.annualized_volatility_pct
        ),
        maximum_annualized_volatility_pct=_maximum(
            points, lambda point: point.annualized_volatility_pct
        ),
        minimum_sharpe_ratio=_minimum(points, lambda point: point.sharpe_ratio),
        maximum_sharpe_ratio=_maximum(points, lambda point: point.sharpe_ratio),
        preview=_preview(points),
    )


def _compact_concentration(analysis) -> CompactConcentrationAnalysis:
    return CompactConcentrationAnalysis(
        evidence_path=f"performance.concentration.top_{analysis.top_n}",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        top_n=analysis.top_n,
        total_absolute_pnl_amount=analysis.total_absolute_pnl_amount,
        top_n_absolute_pnl_share_pct=analysis.top_n_absolute_pnl_share_pct,
        entry_count=len(analysis.entries),
        preview=_preview(analysis.entries),
    )


def _compact_liquidity_costs(analysis) -> CompactLiquidityCostAnalysis:
    return CompactLiquidityCostAnalysis(
        evidence_path="robustness.liquidity_costs.by_symbol",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        total_spread_cost_amount=analysis.total_spread_cost_amount,
        total_impact_cost_amount=analysis.total_impact_cost_amount,
        total_slippage_cost_amount=analysis.total_slippage_cost_amount,
        weighted_average_slippage_bps=analysis.weighted_average_slippage_bps,
        maximum_participation_rate=analysis.maximum_participation_rate,
        fill_count=analysis.fill_count,
        preview=_preview(analysis.entries),
    )


def _compact_drawdown_analysis(analysis) -> CompactDrawdownEpisodeAnalysis:
    return CompactDrawdownEpisodeAnalysis(
        evidence_path=f"risk.drawdown_episodes.top_{analysis.top_n}",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        top_n=analysis.top_n,
        total_episode_count=analysis.total_episode_count,
        worst_drawdown_pct=analysis.worst_drawdown_pct,
        longest_underwater_trading_days=analysis.longest_underwater_trading_days,
        episode_count=len(analysis.episodes),
        preview=_preview(analysis.episodes),
    )


def _compact_tail(analysis: TailAnalysis) -> CompactTailAnalysis:
    return CompactTailAnalysis(
        evidence_path=f"risk.tail.confidence_{int(analysis.confidence * 100)}",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        confidence=analysis.confidence,
        observation_count=analysis.observation_count,
        tail_observation_count=analysis.tail_observation_count,
        value_at_risk_return_pct=analysis.value_at_risk_return_pct,
        expected_shortfall_return_pct=analysis.expected_shortfall_return_pct,
    )


def _compact_worst_periods(analysis) -> CompactWorstPeriodAnalysis:
    periods = analysis.periods
    return CompactWorstPeriodAnalysis(
        evidence_path=(
            f"risk.worst_periods.window_{analysis.window_days}.top_{analysis.top_n}"
        ),
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        window_days=analysis.window_days,
        top_n=analysis.top_n,
        period_count=len(periods),
        start_date=_start_date(periods),
        end_date=_end_date(periods, date_attribute="end_date"),
        minimum_cumulative_return_pct=_minimum(
            periods, lambda period: period.cumulative_return_pct
        ),
        maximum_cumulative_return_pct=_maximum(
            periods, lambda period: period.cumulative_return_pct
        ),
        preview=_preview(periods),
    )


def _compact_variant_comparison(analysis) -> CompactVariantComparison:
    comparisons = analysis.comparisons
    return CompactVariantComparison(
        evidence_path=f"robustness.parameter_comparison.{analysis.metric}",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        metric=analysis.metric,
        comparison_count=len(comparisons),
        minimum_delta_from_baseline=_minimum(
            comparisons, lambda point: point.delta_from_baseline
        ),
        maximum_delta_from_baseline=_maximum(
            comparisons, lambda point: point.delta_from_baseline
        ),
        preview=_preview(comparisons),
    )


def _compact_subperiod_comparison(analysis) -> CompactSubperiodComparison:
    return CompactSubperiodComparison(
        evidence_path=f"robustness.subperiod_comparison.{analysis.metric}",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        metric=analysis.metric,
        mean_metric_value=analysis.mean_metric_value,
        minimum_metric_value=analysis.minimum_metric_value,
        maximum_metric_value=analysis.maximum_metric_value,
        comparison_count=len(analysis.comparisons),
        preview=_preview(analysis.comparisons),
    )


def _compact_execution_comparison(analysis) -> CompactExecutionComparison:
    comparisons = analysis.comparisons
    return CompactExecutionComparison(
        evidence_path=f"robustness.execution_comparison.{analysis.metric}",
        analysis_id=analysis.analysis_id,
        parameters=analysis.parameters,
        source_evidence_paths=analysis.source_evidence_paths,
        metric=analysis.metric,
        comparison_count=len(comparisons),
        minimum_delta_from_baseline=_minimum(
            comparisons, lambda point: point.delta_from_baseline
        ),
        maximum_delta_from_baseline=_maximum(
            comparisons, lambda point: point.delta_from_baseline
        ),
        preview=_preview(comparisons),
    )


def _preview(points: Sequence[_Point]) -> tuple[_Point, ...]:
    if len(points) <= _PREVIEW_SIZE:
        return tuple(points)
    head_size = 3
    return (*points[:head_size], *points[-(_PREVIEW_SIZE - head_size) :])


def _start_date(
    points: Sequence[object], *, date_attribute: str = "date"
) -> date | None:
    if not points:
        return None
    return min(getattr(point, date_attribute) for point in points)


def _end_date(points: Sequence[object], *, date_attribute: str = "date") -> date | None:
    if not points:
        return None
    return max(getattr(point, date_attribute) for point in points)


def _minimum(points: Sequence[_Point], value) -> float | None:
    if not points:
        return None
    return min(value(point) for point in points)


def _maximum(points: Sequence[_Point], value) -> float | None:
    if not points:
        return None
    return max(value(point) for point in points)
