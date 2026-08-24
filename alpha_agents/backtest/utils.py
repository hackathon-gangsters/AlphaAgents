"""Backtest helper functions: price lookup, position sizing, drawdown, metrics."""

from __future__ import annotations

import datetime

import numpy as np
import pandas as pd

from alpha_agents.backtest.models import (
    BacktestMetrics,
    FillTiming,
    OpenPosition,
    PositionSizing,
    Side,
    TimeSeriesPoint,
    Trade,
)

TRADING_DAYS_PER_YEAR = 252

# ----------------------------------------------------------------------
# Price helpers
# ----------------------------------------------------------------------

PriceLookup = dict[str, dict[str, dict[str, float]]]


def build_price_lookup(bars: pd.DataFrame) -> PriceLookup:
    """Build nested dict: {symbol: {date_str: {col: value}}}."""
    lookup: PriceLookup = {}
    for _, row in bars.iterrows():
        sym = str(row["symbol"])
        dt = str(row["date"])
        lookup.setdefault(sym, {})[dt] = {
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "adj_close": float(row["adj_close"]),
        }
    return lookup


def get_price(
    lookup: PriceLookup, symbol: str, date_str: str, col: str
) -> float | None:
    row = lookup.get(symbol, {}).get(date_str)
    if row is None:
        return None
    val = row.get(col)
    return val if val is not None and not np.isnan(val) else None


def fill_price(
    lookup: PriceLookup,
    symbol: str,
    fill_timing: FillTiming,
    current_date: str,
    next_date: str | None,
) -> float | None:
    if fill_timing == FillTiming.SAME_DAY_CLOSE:
        return get_price(lookup, symbol, current_date, "adj_close")
    if next_date is not None:
        return get_price(lookup, symbol, next_date, "open")
    return get_price(lookup, symbol, current_date, "adj_close")


def mark_to_market(
    positions: dict[str, OpenPosition],
    lookup: PriceLookup,
    date_str: str,
) -> float:
    total = 0.0
    for symbol, pos in positions.items():
        price = get_price(lookup, symbol, date_str, "adj_close")
        current = price if price is not None else pos.entry_price
        if pos.side == Side.LONG:
            total += pos.shares * current
        else:
            total -= pos.shares * current
    return total


# ----------------------------------------------------------------------
# Position sizing
# ----------------------------------------------------------------------


def allocate(
    sizing: PositionSizing,
    cash: float,
    positions: dict[str, OpenPosition],
    lookup: PriceLookup,
    date_str: str,
    max_positions: int,
) -> float:
    if sizing == PositionSizing.EQUAL_WEIGHT:
        mtm = mark_to_market(positions, lookup, date_str)
        portfolio_value = cash + mtm
        target = portfolio_value / max_positions
        return min(cash, target)

    raise NotImplementedError(f"Position sizing '{sizing}' not yet supported")


# ----------------------------------------------------------------------
# Drawdown
# ----------------------------------------------------------------------


def compute_drawdown(equity_curve: list[TimeSeriesPoint]) -> list[TimeSeriesPoint]:
    if not equity_curve:
        return []
    running_max = equity_curve[0].value
    result: list[TimeSeriesPoint] = []
    for point in equity_curve:
        running_max = max(running_max, point.value)
        dd = (point.value - running_max) / running_max if running_max > 0 else 0.0
        result.append(TimeSeriesPoint(date=point.date, value=round(dd, 6)))
    return result


# ----------------------------------------------------------------------
# Metrics
# ----------------------------------------------------------------------


def compute_metrics(
    equity_curve: list[TimeSeriesPoint],
    trades: list[Trade],
) -> BacktestMetrics:
    if not equity_curve:
        return empty_metrics()

    values = [p.value for p in equity_curve]
    initial = values[0]
    final = values[-1]

    total_return_pct = (final - initial) / initial * 100 if initial != 0 else 0.0

    n_days = (equity_curve[-1].date - equity_curve[0].date).days
    n_years = max(n_days / 365.25, 1 / 365.25)
    growth = final / initial if initial > 0 else 0.0
    if growth > 0:
        cagr_pct = (growth ** (1 / n_years) - 1) * 100
    else:
        cagr_pct = -100.0

    daily_returns = pd.Series(values).pct_change().dropna()
    mean_daily = daily_returns.mean()
    std_daily = daily_returns.std()

    sharpe = (
        mean_daily / std_daily * np.sqrt(TRADING_DAYS_PER_YEAR)
        if std_daily > 0
        else 0.0
    )

    downside_returns = daily_returns[daily_returns < 0]
    downside_std = downside_returns.std() if len(downside_returns) > 0 else 0.0
    sortino = (
        mean_daily / downside_std * np.sqrt(TRADING_DAYS_PER_YEAR)
        if downside_std > 0
        else 0.0
    )

    running_max_s = pd.Series(values).cummax()
    max_dd_pct = ((pd.Series(values) - running_max_s) / running_max_s).min() * 100

    calmar = cagr_pct / abs(max_dd_pct) if max_dd_pct != 0 else 0.0

    num_trades = len(trades)
    if num_trades > 0:
        wins = [t for t in trades if t.pnl_pct > 0]
        losses = [t for t in trades if t.pnl_pct <= 0]
        win_rate_pct = len(wins) / num_trades * 100
        total_win = sum(t.pnl_pct for t in wins)
        total_loss = abs(sum(t.pnl_pct for t in losses))
        profit_factor = total_win / total_loss if total_loss > 0 else float("inf")
        avg_holding = sum(t.holding_days for t in trades) / num_trades
    else:
        win_rate_pct = 0.0
        profit_factor = 0.0
        avg_holding = 0.0

    return BacktestMetrics(
        total_return_pct=round(float(total_return_pct), 4),
        cagr_pct=round(float(cagr_pct), 4),
        max_drawdown_pct=round(float(max_dd_pct), 4),
        sharpe_ratio=round(float(sharpe), 4),
        sortino_ratio=round(float(sortino), 4),
        calmar_ratio=round(float(calmar), 4),
        win_rate_pct=round(float(win_rate_pct), 2),
        profit_factor=round(float(profit_factor), 4),
        num_trades=num_trades,
        avg_holding_days=round(float(avg_holding), 1),
    )


def empty_metrics() -> BacktestMetrics:
    return BacktestMetrics(
        total_return_pct=0.0,
        cagr_pct=0.0,
        max_drawdown_pct=0.0,
        sharpe_ratio=0.0,
        sortino_ratio=0.0,
        calmar_ratio=0.0,
        win_rate_pct=0.0,
        profit_factor=0.0,
        num_trades=0,
        avg_holding_days=0.0,
    )


# ----------------------------------------------------------------------
# Utilities
# ----------------------------------------------------------------------


def parse_date(date_str: str) -> datetime.date:
    return datetime.date.fromisoformat(str(date_str)[:10])
