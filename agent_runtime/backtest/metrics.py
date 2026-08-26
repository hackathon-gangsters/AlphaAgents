"""Pure portfolio metric helpers with explicit units and edge-case behavior."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from agent_runtime.backtest.models import (
    BacktestMetrics,
    DrawdownPoint,
    EquityPoint,
    ReturnPoint,
    Trade,
)

TRADING_DAYS_PER_YEAR = 252


def compute_drawdown(equity_curve: Sequence[EquityPoint]) -> tuple[DrawdownPoint, ...]:
    """Return decimal drawdowns, where ``-0.2`` is a 20% drawdown."""
    running_max: float | None = None
    result: list[DrawdownPoint] = []
    for point in equity_curve:
        running_max = (
            point.value if running_max is None else max(running_max, point.value)
        )
        drawdown = (point.value - running_max) / running_max if running_max > 0 else 0.0
        result.append(DrawdownPoint(date=point.date, value=round(drawdown, 10)))
    return tuple(result)


def compute_daily_returns(
    equity_curve: Sequence[EquityPoint], *, initial_capital: float
) -> tuple[ReturnPoint, ...]:
    """Calculate decimal end-of-day returns against the declared capital base."""
    previous = initial_capital
    result: list[ReturnPoint] = []
    for point in equity_curve:
        value = (point.value / previous - 1) if previous else 0.0
        result.append(ReturnPoint(date=point.date, value=float(value)))
        previous = point.value
    return tuple(result)


def compute_metrics(
    equity_curve: Sequence[EquityPoint],
    trades: Sequence[Trade],
    *,
    initial_capital: float | None = None,
) -> BacktestMetrics:
    """Compute metrics using sample volatility and a 252-day convention.

    Empty curves and zero-volatility series return zero ratios.  Winning trades
    with no losses use the JSON-safe string ``"infinity"`` for profit factor.
    """
    if not equity_curve:
        return _empty_metrics()
    baseline = initial_capital if initial_capital is not None else equity_curve[0].value
    final = equity_curve[-1].value
    total_return = (final / baseline - 1) * 100 if baseline else 0.0
    calendar_days = max((equity_curve[-1].date - equity_curve[0].date).days, 1)
    years = calendar_days / 365.25
    growth = final / baseline if baseline > 0 else 0.0
    cagr = (growth ** (1 / years) - 1) * 100 if growth > 0 else -100.0

    returns = np.array(
        [
            point.value
            for point in compute_daily_returns(equity_curve, initial_capital=baseline)
        ],
        dtype=float,
    )
    mean_return = float(returns.mean()) if len(returns) else 0.0
    std_return = float(returns.std(ddof=1)) if len(returns) > 1 else 0.0
    downside = returns[returns < 0]
    downside_std = float(downside.std(ddof=1)) if len(downside) > 1 else 0.0
    annualized_volatility = std_return * np.sqrt(TRADING_DAYS_PER_YEAR) * 100
    downside_deviation = downside_std * np.sqrt(TRADING_DAYS_PER_YEAR) * 100
    sharpe = (
        mean_return / std_return * np.sqrt(TRADING_DAYS_PER_YEAR) if std_return else 0.0
    )
    sortino = (
        mean_return / downside_std * np.sqrt(TRADING_DAYS_PER_YEAR)
        if downside_std
        else 0.0
    )
    drawdowns = compute_drawdown(equity_curve)
    max_drawdown = min((point.value for point in drawdowns), default=0.0) * 100
    calmar = cagr / abs(max_drawdown) if max_drawdown else 0.0
    wins = [trade for trade in trades if trade.pnl_amount > 0]
    losses = [trade for trade in trades if trade.pnl_amount <= 0]
    total_wins = sum(trade.pnl_amount for trade in wins)
    total_losses = abs(sum(trade.pnl_amount for trade in losses))
    profit_factor: float | str
    if not trades:
        profit_factor = 0.0
    elif total_losses == 0 and total_wins > 0:
        profit_factor = "infinity"
    elif total_losses == 0:
        profit_factor = 0.0
    else:
        profit_factor = total_wins / total_losses

    return BacktestMetrics(
        total_return_pct=_rounded(total_return),
        cagr_pct=_rounded(cagr),
        max_drawdown_pct=_rounded(min(max_drawdown, 0.0)),
        sharpe_ratio=_rounded(sharpe),
        sortino_ratio=_rounded(sortino),
        calmar_ratio=_rounded(calmar),
        annualized_volatility_pct=_rounded(max(annualized_volatility, 0.0)),
        downside_deviation_pct=_rounded(max(downside_deviation, 0.0)),
        worst_day_return_pct=_rounded((returns.min() if len(returns) else 0.0) * 100),
        win_rate_pct=_rounded((len(wins) / len(trades) * 100) if trades else 0.0),
        profit_factor="infinity"
        if profit_factor == "infinity"
        else _rounded(profit_factor),
        num_trades=len(trades),
        avg_holding_days=_rounded(
            sum(trade.holding_days for trade in trades) / len(trades) if trades else 0.0
        ),
    )


def _empty_metrics() -> BacktestMetrics:
    return BacktestMetrics(
        total_return_pct=0.0,
        cagr_pct=0.0,
        max_drawdown_pct=0.0,
        sharpe_ratio=0.0,
        sortino_ratio=0.0,
        calmar_ratio=0.0,
        annualized_volatility_pct=0.0,
        downside_deviation_pct=0.0,
        worst_day_return_pct=0.0,
        win_rate_pct=0.0,
        profit_factor=0.0,
        num_trades=0,
        avg_holding_days=0.0,
    )


def _rounded(value: float, digits: int = 8) -> float:
    return round(float(value), digits)
