"""Deterministic, runtime-owned backtesting primitives.

The package deliberately has no dependency on :mod:`alpha_agents`.  Workflow
code supplies a frozen experiment and market-data snapshot; this package
validates and executes the numerical portion of that experiment.
"""

from agent_runtime.backtest.contracts import MarketDataRequest
from agent_runtime.backtest.data import (
    HistoricalDataProvider,
    InMemoryHistoricalDataProvider,
    MarketBar,
    MarketDataAcquisitionError,
    MarketDataSnapshot,
    TransientMarketDataAcquisitionError,
    YFinanceDataProvider,
)
from agent_runtime.backtest.engine import BacktestEngine
from agent_runtime.backtest.models import (
    ENGINE_VERSION,
    BacktestConfig,
    BacktestMetrics,
    BacktestResult,
    FillExecution,
    FillTiming,
    FrozenBacktestConfig,
    LiquidityModelSpec,
    PositionSizing,
    RunKind,
    Side,
    Signal,
)

__all__ = [
    "ENGINE_VERSION",
    "BacktestConfig",
    "BacktestEngine",
    "BacktestMetrics",
    "BacktestResult",
    "FillExecution",
    "FillTiming",
    "FrozenBacktestConfig",
    "LiquidityModelSpec",
    "HistoricalDataProvider",
    "InMemoryHistoricalDataProvider",
    "MarketBar",
    "MarketDataAcquisitionError",
    "MarketDataSnapshot",
    "MarketDataRequest",
    "PositionSizing",
    "RunKind",
    "Side",
    "Signal",
    "TransientMarketDataAcquisitionError",
    "YFinanceDataProvider",
]
