"""Pure, typed calculations over completed validation experiment results.

The functions in this module do not know about agents, prompts, reports, or
job storage.  Callers provide only immutable engine/evidence models and the
small, already-validated calculation parameters that identify the result.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from agent_runtime.backtest.metrics import TRADING_DAYS_PER_YEAR
from agent_runtime.backtest.models import (
    BacktestMetrics,
    DrawdownPoint,
    ReturnPoint,
    Trade,
)
from agent_runtime.workflow.validation.models import (
    AnalysisParameter,
    AttributionAnalysis,
    AttributionEntry,
    ConcentrationAnalysis,
    ConcentrationEntry,
    DrawdownEpisode,
    DrawdownEpisodeAnalysis,
    ExecutionAssumptionResult,
    ExecutionComparison,
    ExecutionComparisonMetric,
    ExecutionComparisonPoint,
    LiquidityCostAnalysis,
    LiquidityCostEntry,
    ParameterComparisonMetric,
    RollingPerformanceAnalysis,
    RollingPerformancePoint,
    SubperiodComparison,
    SubperiodComparisonMetric,
    SubperiodComparisonPoint,
    SubperiodResult,
    TailAnalysis,
    VariantComparison,
    VariantComparisonPoint,
    VariantResult,
    WorstPeriod,
    WorstPeriodAnalysis,
)


def compute_rolling_performance(
    returns: Sequence[ReturnPoint],
    *,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    window_days: int,
) -> RollingPerformanceAnalysis:
    """Calculate rolling compounded returns, sample volatility, and Sharpe.

    Returns are decimal daily returns.  Volatility and Sharpe use the same
    sample-standard-deviation and 252-trading-day convention as the backtest
    metrics.  A zero-volatility window has a Sharpe ratio of zero.
    """
    if window_days < 2:
        raise ValueError("window_days must be at least two")
    _validate_ordered_points(returns)
    _require_finite(
        np.asarray([point.value for point in returns], dtype=float), "daily returns"
    )

    points: list[RollingPerformancePoint] = []
    for end_index in range(window_days - 1, len(returns)):
        window = returns[end_index - window_days + 1 : end_index + 1]
        values = np.asarray([point.value for point in window], dtype=float)
        cumulative_return_pct = (float(np.prod(1 + values)) - 1) * 100
        standard_deviation = float(values.std(ddof=1))
        annualized_volatility_pct = (
            standard_deviation * math.sqrt(TRADING_DAYS_PER_YEAR) * 100
        )
        sharpe_ratio = (
            float(values.mean()) / standard_deviation * math.sqrt(TRADING_DAYS_PER_YEAR)
            if standard_deviation
            else 0.0
        )
        points.append(
            RollingPerformancePoint(
                end_date=window[-1].date,
                cumulative_return_pct=_rounded(cumulative_return_pct),
                annualized_volatility_pct=_rounded(annualized_volatility_pct),
                sharpe_ratio=_rounded(sharpe_ratio),
            )
        )

    return RollingPerformanceAnalysis(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="window_days", value=window_days),),
        source_evidence_paths=source_evidence_paths,
        window_days=window_days,
        points=tuple(points),
    )


def compute_attribution(
    trades: Sequence[Trade],
    *,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    dimension: str,
) -> AttributionAnalysis:
    """Attribute realized baseline PnL by symbol using dollar PnL, not PnL %s."""
    if dimension != "symbol":
        raise ValueError("only symbol attribution is supported")

    pnl_by_symbol: dict[str, float] = {}
    trades_by_symbol: dict[str, int] = {}
    for trade in trades:
        pnl_by_symbol[trade.symbol] = (
            pnl_by_symbol.get(trade.symbol, 0.0) + trade.pnl_amount
        )
        trades_by_symbol[trade.symbol] = trades_by_symbol.get(trade.symbol, 0) + 1

    total_net_pnl_amount = sum(pnl_by_symbol.values())
    entries = tuple(
        AttributionEntry(
            symbol=symbol,
            net_pnl_amount=_rounded(net_pnl_amount),
            share_of_net_pnl_pct=_rounded(
                net_pnl_amount / total_net_pnl_amount * 100
                if total_net_pnl_amount
                else 0.0
            ),
            trade_count=trades_by_symbol[symbol],
        )
        for symbol, net_pnl_amount in sorted(
            pnl_by_symbol.items(), key=lambda item: (-item[1], item[0])
        )
    )
    return AttributionAnalysis(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="dimension", value=dimension),),
        source_evidence_paths=source_evidence_paths,
        dimension="symbol",
        total_net_pnl_amount=_rounded(total_net_pnl_amount),
        entries=entries,
    )


def compute_liquidity_costs(
    trades: Sequence[Trade],
    *,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
) -> LiquidityCostAnalysis:
    """Summarize modeled baseline spread and impact costs by symbol.

    The engine records fill diagnostics only when the frozen liquidity model is
    enabled.  This function deliberately ignores legacy/no-model fills so it
    remains safe on a completed experiment with no such diagnostics.
    """
    by_symbol: dict[str, dict[str, float | int]] = {}
    total_spread = 0.0
    total_impact = 0.0
    total_reference_notional = 0.0
    maximum_participation = 0.0
    fill_count = 0

    for trade in trades:
        for execution in (trade.entry_execution, trade.exit_execution):
            if execution is None:
                continue
            entry = by_symbol.setdefault(
                trade.symbol,
                {
                    "spread_cost_amount": 0.0,
                    "impact_cost_amount": 0.0,
                    "fill_count": 0,
                },
            )
            entry["spread_cost_amount"] = float(entry["spread_cost_amount"]) + (
                execution.spread_cost_amount
            )
            entry["impact_cost_amount"] = float(entry["impact_cost_amount"]) + (
                execution.impact_cost_amount
            )
            entry["fill_count"] = int(entry["fill_count"]) + 1
            total_spread += execution.spread_cost_amount
            total_impact += execution.impact_cost_amount
            total_reference_notional += execution.reference_notional
            maximum_participation = max(
                maximum_participation, execution.participation_rate
            )
            fill_count += 1

    entries = tuple(
        LiquidityCostEntry(
            symbol=symbol,
            spread_cost_amount=_rounded(float(values["spread_cost_amount"])),
            impact_cost_amount=_rounded(float(values["impact_cost_amount"])),
            total_slippage_cost_amount=_rounded(
                float(values["spread_cost_amount"])
                + float(values["impact_cost_amount"])
            ),
            fill_count=int(values["fill_count"]),
        )
        for symbol, values in sorted(
            by_symbol.items(),
            key=lambda item: (
                -(
                    float(item[1]["spread_cost_amount"])
                    + float(item[1]["impact_cost_amount"])
                ),
                item[0],
            ),
        )
    )
    total_slippage = total_spread + total_impact
    return LiquidityCostAnalysis(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="dimension", value="symbol"),),
        source_evidence_paths=source_evidence_paths,
        total_spread_cost_amount=_rounded(total_spread),
        total_impact_cost_amount=_rounded(total_impact),
        total_slippage_cost_amount=_rounded(total_slippage),
        weighted_average_slippage_bps=_rounded(
            total_slippage / total_reference_notional * 10_000
            if total_reference_notional
            else 0.0
        ),
        maximum_participation_rate=_rounded(maximum_participation),
        fill_count=fill_count,
        entries=entries,
    )


def compute_concentration(
    trades: Sequence[Trade],
    *,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    top_n: int,
) -> ConcentrationAnalysis:
    """Measure how much absolute realized PnL is concentrated by symbol."""
    if top_n < 1:
        raise ValueError("top_n must be at least one")

    absolute_pnl_by_symbol: dict[str, float] = {}
    for trade in trades:
        absolute_pnl_by_symbol[trade.symbol] = absolute_pnl_by_symbol.get(
            trade.symbol, 0.0
        ) + abs(trade.pnl_amount)
    total_absolute_pnl_amount = sum(absolute_pnl_by_symbol.values())
    ranked = sorted(
        absolute_pnl_by_symbol.items(), key=lambda item: (-item[1], item[0])
    )
    entries = tuple(
        ConcentrationEntry(
            symbol=symbol,
            absolute_pnl_amount=_rounded(absolute_pnl_amount),
            absolute_pnl_share_pct=_rounded(
                absolute_pnl_amount / total_absolute_pnl_amount * 100
                if total_absolute_pnl_amount
                else 0.0
            ),
        )
        for symbol, absolute_pnl_amount in ranked[:top_n]
    )
    return ConcentrationAnalysis(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="top_n", value=top_n),),
        source_evidence_paths=source_evidence_paths,
        top_n=top_n,
        total_absolute_pnl_amount=_rounded(total_absolute_pnl_amount),
        top_n_absolute_pnl_share_pct=_rounded(
            sum(entry.absolute_pnl_share_pct for entry in entries)
        ),
        entries=entries,
    )


def compute_drawdown_episodes(
    drawdown_series: Sequence[DrawdownPoint],
    *,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    top_n: int,
) -> DrawdownEpisodeAnalysis:
    """Identify contiguous below-peak drawdown episodes.

    The reported episode end is the last negative drawdown observation.  If a
    later non-negative observation exists, it is recorded as the recovery
    date; otherwise the episode remains unrecovered at the end of the run.
    """
    if top_n < 1:
        raise ValueError("top_n must be at least one")
    _validate_ordered_points(drawdown_series)
    _require_finite(
        np.asarray([point.value for point in drawdown_series], dtype=float),
        "drawdown series values",
    )

    episodes: list[DrawdownEpisode] = []
    index = 0
    while index < len(drawdown_series):
        if drawdown_series[index].value >= 0:
            index += 1
            continue

        start_index = index
        while index < len(drawdown_series) and drawdown_series[index].value < 0:
            index += 1
        end_index = index - 1
        episode_points = drawdown_series[start_index : end_index + 1]
        trough_index = min(
            range(len(episode_points)), key=lambda offset: episode_points[offset].value
        )
        recovery_point = (
            drawdown_series[index] if index < len(drawdown_series) else None
        )
        episodes.append(
            DrawdownEpisode(
                start_date=episode_points[0].date,
                trough_date=episode_points[trough_index].date,
                end_date=episode_points[-1].date,
                recovery_date=recovery_point.date
                if recovery_point is not None
                else None,
                max_drawdown_pct=_rounded(
                    min(point.value for point in episode_points) * 100
                ),
                underwater_trading_days=len(episode_points),
                recovery_trading_days=(index - start_index)
                if recovery_point is not None
                else None,
            )
        )

    ranked = sorted(
        episodes, key=lambda episode: (episode.max_drawdown_pct, episode.start_date)
    )
    return DrawdownEpisodeAnalysis(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="top_n", value=top_n),),
        source_evidence_paths=source_evidence_paths,
        top_n=top_n,
        total_episode_count=len(episodes),
        worst_drawdown_pct=ranked[0].max_drawdown_pct if ranked else 0.0,
        longest_underwater_trading_days=max(
            (episode.underwater_trading_days for episode in episodes), default=0
        ),
        episodes=tuple(ranked[:top_n]),
    )


def compute_tail_metrics(
    returns: Sequence[ReturnPoint],
    *,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    confidence: float,
) -> TailAnalysis:
    """Calculate historical daily-return VaR and expected shortfall."""
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    _validate_ordered_points(returns)
    values = np.asarray([point.value for point in returns], dtype=float)
    _require_finite(values, "daily returns")
    if not len(values):
        value_at_risk = 0.0
        expected_shortfall = 0.0
        tail_observation_count = 0
    else:
        value_at_risk = float(np.quantile(values, 1 - confidence))
        tail_returns = values[values <= value_at_risk]
        expected_shortfall = float(tail_returns.mean())
        tail_observation_count = len(tail_returns)
    return TailAnalysis(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="confidence", value=confidence),),
        source_evidence_paths=source_evidence_paths,
        confidence=confidence,
        observation_count=len(values),
        tail_observation_count=tail_observation_count,
        value_at_risk_return_pct=_rounded(value_at_risk * 100),
        expected_shortfall_return_pct=_rounded(expected_shortfall * 100),
    )


def compute_worst_periods(
    returns: Sequence[ReturnPoint],
    *,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    window_days: int,
    top_n: int,
) -> WorstPeriodAnalysis:
    """Rank completed rolling baseline-return windows from worst to best."""
    if window_days < 2:
        raise ValueError("window_days must be at least two")
    if top_n < 1:
        raise ValueError("top_n must be at least one")
    _validate_ordered_points(returns)
    _require_finite(
        np.asarray([point.value for point in returns], dtype=float), "daily returns"
    )

    periods = [
        WorstPeriod(
            start_date=window[0].date,
            end_date=window[-1].date,
            cumulative_return_pct=_rounded(
                (float(np.prod([1 + point.value for point in window])) - 1) * 100
            ),
        )
        for end_index in range(window_days - 1, len(returns))
        for window in (returns[end_index - window_days + 1 : end_index + 1],)
    ]
    ranked = sorted(
        periods, key=lambda period: (period.cumulative_return_pct, period.end_date)
    )
    return WorstPeriodAnalysis(
        analysis_id=analysis_id,
        parameters=(
            AnalysisParameter(name="window_days", value=window_days),
            AnalysisParameter(name="top_n", value=top_n),
        ),
        source_evidence_paths=source_evidence_paths,
        window_days=window_days,
        top_n=top_n,
        periods=tuple(ranked[:top_n]),
    )


def compare_execution_assumptions(
    execution_assumptions: Sequence[ExecutionAssumptionResult],
    *,
    baseline_metrics: BacktestMetrics,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    metric: ExecutionComparisonMetric,
) -> ExecutionComparison:
    """Compare completed cost and delay reruns without creating a new run."""
    baseline_metric_value = _metric_value(baseline_metrics, metric)
    comparisons = tuple(
        ExecutionComparisonPoint(
            variant_id=variant.variant_id,
            run_id=variant.run_id,
            assumption=variant.assumption,
            value=variant.value,
            parameters=variant.parameters,
            baseline_metric_value=baseline_metric_value,
            variant_metric_value=_metric_value(variant.metrics, metric),
            delta_from_baseline=_rounded(
                _metric_value(variant.metrics, metric) - baseline_metric_value
            ),
        )
        for variant in execution_assumptions
    )
    return ExecutionComparison(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="metric", value=metric),),
        source_evidence_paths=source_evidence_paths,
        metric=metric,
        comparisons=comparisons,
    )


def compare_parameter_variants(
    variants: Sequence[VariantResult],
    *,
    baseline_metrics: BacktestMetrics,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    metric: ParameterComparisonMetric,
) -> VariantComparison:
    """Compare only completed preregistered parameter reruns with baseline."""
    baseline_metric_value = _metric_value(baseline_metrics, metric)
    return VariantComparison(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="metric", value=metric),),
        source_evidence_paths=source_evidence_paths,
        metric=metric,
        comparisons=tuple(
            VariantComparisonPoint(
                variant_id=variant.variant_id,
                run_id=variant.run_id,
                baseline_metric_value=baseline_metric_value,
                variant_metric_value=_metric_value(variant.metrics, metric),
                delta_from_baseline=_rounded(
                    _metric_value(variant.metrics, metric) - baseline_metric_value
                ),
            )
            for variant in variants
        ),
    )


def compare_subperiods(
    subperiods: Sequence[SubperiodResult],
    *,
    analysis_id: str,
    source_evidence_paths: tuple[str, ...],
    metric: SubperiodComparisonMetric,
) -> SubperiodComparison:
    """Summarize a completed metric across preregistered time-stability runs."""
    comparisons = tuple(
        SubperiodComparisonPoint(
            subperiod_id=subperiod.subperiod_id,
            run_id=subperiod.run_id,
            start_date=subperiod.start_date,
            end_date=subperiod.end_date,
            metric_value=_metric_value(subperiod.metrics, metric),
        )
        for subperiod in subperiods
    )
    values = [comparison.metric_value for comparison in comparisons]
    return SubperiodComparison(
        analysis_id=analysis_id,
        parameters=(AnalysisParameter(name="metric", value=metric),),
        source_evidence_paths=source_evidence_paths,
        metric=metric,
        mean_metric_value=_rounded(float(np.mean(values))) if values else 0.0,
        minimum_metric_value=_rounded(min(values)) if values else 0.0,
        maximum_metric_value=_rounded(max(values)) if values else 0.0,
        comparisons=comparisons,
    )


def _metric_value(metrics: BacktestMetrics, metric: ExecutionComparisonMetric) -> float:
    value = getattr(metrics, metric)
    if not isinstance(value, int | float) or not math.isfinite(value):
        raise ValueError(f"{metric} must be a finite numeric backtest metric")
    return float(value)


def _validate_ordered_points(points: Sequence[ReturnPoint | DrawdownPoint]) -> None:
    dates = [point.date for point in points]
    if dates != sorted(dates) or len(dates) != len(set(dates)):
        raise ValueError("series points must have unique ascending dates")


def _require_finite(values: np.ndarray, label: str) -> None:
    if not np.isfinite(values).all():
        raise ValueError(f"{label} must be finite")


def _rounded(value: float, digits: int = 8) -> float:
    return round(float(value), digits)
