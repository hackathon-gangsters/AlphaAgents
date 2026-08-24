"""Data models for the backtest pipeline.

StrategyConfig fully describes a backtest run.
BacktestResult holds the simulation output: equity curve, drawdown series,
completed trades, and typed performance metrics.
"""

from __future__ import annotations

import datetime
from enum import Enum

from pydantic import BaseModel


class PositionSizing(str, Enum):
    EQUAL_WEIGHT = "equal_weight"
    INVERSE_VOLATILITY = "inverse_volatility"


class FillTiming(str, Enum):
    NEXT_DAY_OPEN = "next_day_open"
    SAME_DAY_CLOSE = "same_day_close"


class Side(str, Enum):
    LONG = "long"
    SHORT = "short"


class Signal(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    SHORT = "SHORT"
    COVER = "COVER"
    HOLD = "HOLD"


class StrategyConfig(BaseModel):
    """Everything needed to fully specify and reproduce a backtest run."""

    universe: list[str]
    start_date: datetime.date
    end_date: datetime.date
    entry_rule: str
    exit_rule: str
    position_sizing: PositionSizing = PositionSizing.EQUAL_WEIGHT
    max_positions: int = 10
    fill_timing: FillTiming = FillTiming.NEXT_DAY_OPEN
    trading_fee_pct: float = 0.001
    generated_code: str = ""


class TimeSeriesPoint(BaseModel):
    """Single dated value — used for equity curve, drawdown series, etc."""

    date: datetime.date
    value: float


class OpenPosition(BaseModel):
    """Tracker for an open position during simulation."""

    symbol: str
    side: Side
    entry_date: datetime.date
    entry_price: float
    shares: float
    cost_basis: float


class Trade(BaseModel):
    """A completed round-trip trade."""

    symbol: str
    side: Side
    entry_date: datetime.date
    exit_date: datetime.date
    entry_price: float
    exit_price: float
    pnl_pct: float
    holding_days: int


class BacktestMetrics(BaseModel):
    """Typed performance metrics computed from the equity curve and trades."""

    total_return_pct: float
    cagr_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    win_rate_pct: float
    profit_factor: float
    num_trades: int
    avg_holding_days: float


class BacktestResult(BaseModel):
    """Output of a backtest run."""

    config: StrategyConfig
    equity_curve: list[TimeSeriesPoint]
    drawdown_series: list[TimeSeriesPoint]
    trades: list[Trade]
    metrics: BacktestMetrics
