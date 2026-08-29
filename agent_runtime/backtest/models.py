"""Immutable contracts owned by the deterministic backtest engine."""

from __future__ import annotations

import math
from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent_runtime.backtest.contracts import MarketDataRequest

ENGINE_VERSION = "validation-engine-v2"


class FrozenBacktestModel(BaseModel):
    """Strict models for values that affect a backtest result."""

    model_config = ConfigDict(extra="forbid", frozen=True)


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


class RunKind(str, Enum):
    BASELINE = "baseline"
    BENCHMARK = "benchmark"
    PARAMETER = "parameter"
    COST = "cost"
    DELAY = "delay"
    LIQUIDITY = "liquidity"
    SUBPERIOD = "subperiod"


class LiquidityModelSpec(FrozenBacktestModel):
    """Frozen daily-bar proxy for spread crossing and market impact.

    The model is deliberately restricted to inputs available from the already
    acquired OHLCV snapshot.  Its parameters are included in every backtest
    configuration so the exact execution assumptions are reproducible.
    """

    model: Literal["daily_ohlcv_v1"] = "daily_ohlcv_v1"
    lookback_trading_days: int = Field(ge=20, le=252)
    spread_multiplier: float = Field(gt=0, le=10)
    impact_coefficient: float = Field(gt=0, le=10)
    max_participation_rate: float = Field(gt=0, le=1)


class FrozenBacktestConfig(FrozenBacktestModel):
    """All numerical and execution assumptions for one engine run.

    ``transaction_cost_bps`` is the *round-trip* cost.  The engine applies one
    half at entry and the other half at exit, including forced liquidation.
    """

    run_id: str = Field(min_length=1)
    run_kind: RunKind = RunKind.BASELINE
    universe: tuple[str, ...] = Field(min_length=1)
    market_data: MarketDataRequest
    initial_capital: float = Field(gt=0)
    position_sizing: PositionSizing = PositionSizing.EQUAL_WEIGHT
    max_positions: int = Field(gt=0)
    fill_timing: FillTiming = FillTiming.NEXT_DAY_OPEN
    transaction_cost_bps: float = Field(default=0, ge=0, le=10_000)
    liquidity_model: LiquidityModelSpec | None = None
    allow_short: bool = False
    execution_delay_trading_days: int = Field(default=0, ge=0, le=20)
    strategy_parameters: dict[str, str | bool | int | float] = Field(
        default_factory=dict
    )
    engine_version: str = Field(default=ENGINE_VERSION, min_length=1)
    # The generated strategies receive the current close in their data frame.
    # A same-day close fill would therefore be a look-ahead trade unless the
    # caller explicitly establishes otherwise.  Validation plans use next-open.
    signal_uses_close: bool = True

    @field_validator("universe")
    @classmethod
    def universe_must_be_unique(cls, universe: tuple[str, ...]) -> tuple[str, ...]:
        cleaned = tuple(symbol.strip().upper() for symbol in universe)
        if any(not symbol for symbol in cleaned):
            raise ValueError("universe symbols must be non-empty")
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("universe symbols must be unique")
        return cleaned

    @field_validator("strategy_parameters")
    @classmethod
    def parameters_must_be_finite(
        cls, parameters: dict[str, str | bool | int | float]
    ) -> dict[str, str | bool | int | float]:
        for name, value in parameters.items():
            if not name.strip():
                raise ValueError("strategy parameter names must be non-empty")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError("strategy parameter values must be finite")
        return parameters

    @model_validator(mode="after")
    def config_is_feasible(self) -> FrozenBacktestConfig:
        if self.max_positions > len(self.universe):
            raise ValueError("max_positions cannot exceed universe size")
        if self.fill_timing == FillTiming.SAME_DAY_CLOSE and self.signal_uses_close:
            raise ValueError(
                "same_day_close cannot be used when signals observe that day's close"
            )
        return self

    @property
    def start_date(self) -> date:
        return self.market_data.test_start_date

    @property
    def end_date(self) -> date:
        return self.market_data.test_end_date

    @property
    def fee_per_fill_rate(self) -> float:
        """Decimal fee charged on each side of a round trip."""
        return self.transaction_cost_bps / 20_000


# A concise alias is convenient at the execution boundary.
BacktestConfig = FrozenBacktestConfig


class EquityPoint(FrozenBacktestModel):
    date: date
    value: float


class DrawdownPoint(FrozenBacktestModel):
    date: date
    value: float = Field(le=0)


class ReturnPoint(FrozenBacktestModel):
    """One decimal daily return, e.g. 0.01 for a one-percent return."""

    date: date
    value: float


class PortfolioValuePoint(FrozenBacktestModel):
    """Daily accounting values, retained so invariants are inspectable."""

    date: date
    cash: float
    long_market_value: float = Field(ge=0)
    short_liability: float = Field(ge=0)
    equity: float

    @model_validator(mode="after")
    def equity_matches_components(self) -> PortfolioValuePoint:
        expected = self.cash + self.long_market_value - self.short_liability
        if not math.isclose(self.equity, expected, rel_tol=0, abs_tol=0.01):
            raise ValueError(
                "equity must equal cash + long market value - short liability"
            )
        return self


class OpenPosition(FrozenBacktestModel):
    symbol: str
    side: Side
    entry_date: date
    entry_price: float = Field(gt=0)
    shares: float = Field(gt=0)
    entry_notional: float = Field(gt=0)
    entry_fee: float = Field(ge=0)
    entry_execution: FillExecution | None = None


class FillExecution(FrozenBacktestModel):
    """Deterministic liquidity inputs and costs for one completed fill."""

    reference_price: float = Field(gt=0)
    executed_price: float = Field(gt=0)
    spread_rate: float = Field(ge=0, lt=1)
    impact_rate: float = Field(ge=0, lt=1)
    total_adverse_rate: float = Field(ge=0, lt=1)
    reference_notional: float = Field(gt=0)
    spread_cost_amount: float = Field(ge=0)
    impact_cost_amount: float = Field(ge=0)
    lagged_adv_dollars: float = Field(gt=0)
    daily_volatility: float = Field(ge=0)
    participation_rate: float = Field(ge=0, le=1)


class Trade(FrozenBacktestModel):
    symbol: str
    side: Side
    entry_date: date
    exit_date: date
    entry_price: float = Field(gt=0)
    exit_price: float = Field(gt=0)
    shares: float = Field(gt=0)
    entry_fee: float = Field(ge=0)
    exit_fee: float = Field(ge=0)
    entry_execution: FillExecution | None = None
    exit_execution: FillExecution | None = None
    pnl_amount: float
    pnl_pct: float
    holding_days: int = Field(ge=0)

    @model_validator(mode="after")
    def trade_dates_are_ordered(self) -> Trade:
        if self.exit_date < self.entry_date:
            raise ValueError("trade exit_date cannot precede entry_date")
        return self


class BacktestMetrics(FrozenBacktestModel):
    """Metrics with units encoded in field names.

    Volatility uses the sample standard deviation (``ddof=1``) and the common
    252-trading-day annualisation convention.
    """

    total_return_pct: float
    cagr_pct: float
    max_drawdown_pct: float = Field(le=0)
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    annualized_volatility_pct: float = Field(ge=0)
    downside_deviation_pct: float = Field(ge=0)
    worst_day_return_pct: float
    win_rate_pct: float = Field(ge=0, le=100)
    profit_factor: float | Literal["infinity"]
    num_trades: int = Field(ge=0)
    avg_holding_days: float = Field(ge=0)


class BacktestResult(FrozenBacktestModel):
    """Pure engine output; it is not ValidationEvidence."""

    run_id: str
    run_kind: RunKind
    config: FrozenBacktestConfig
    equity_curve: tuple[EquityPoint, ...]
    drawdown_series: tuple[DrawdownPoint, ...]
    daily_returns: tuple[ReturnPoint, ...]
    portfolio_values: tuple[PortfolioValuePoint, ...]
    trades: tuple[Trade, ...]
    metrics: BacktestMetrics
    warnings: tuple[str, ...] = ()

    @model_validator(mode="after")
    def result_series_are_aligned(self) -> BacktestResult:
        expected_length = len(self.equity_curve)
        if len(self.drawdown_series) != expected_length:
            raise ValueError("drawdown_series must align with equity_curve")
        if len(self.daily_returns) != expected_length:
            raise ValueError("daily_returns must align with equity_curve")
        if len(self.portfolio_values) != expected_length:
            raise ValueError("portfolio_values must align with equity_curve")
        return self
