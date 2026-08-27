"""Day-by-day deterministic portfolio simulation over a frozen bar snapshot."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

import pandas as pd

from agent_runtime.backtest.data import HistoricalDataProvider, MarketDataSnapshot
from agent_runtime.backtest.metrics import (
    compute_daily_returns,
    compute_drawdown,
    compute_metrics,
)
from agent_runtime.backtest.models import (
    BacktestResult,
    EquityPoint,
    FillTiming,
    FrozenBacktestConfig,
    OpenPosition,
    PortfolioValuePoint,
    PositionSizing,
    Side,
    Signal,
    Trade,
)
from agent_runtime.backtest.sandbox import execute_signal_function


@dataclass(frozen=True)
class _Order:
    symbol: str
    signal: Signal
    signal_date: date


class BacktestEngine:
    """Run a frozen parameterized strategy without accessing old application code."""

    def __init__(self, provider: HistoricalDataProvider | None = None) -> None:
        self._provider = provider

    def run(
        self,
        config: FrozenBacktestConfig,
        strategy_code: str,
        *,
        snapshot: MarketDataSnapshot | None = None,
    ) -> BacktestResult:
        """Run one strategy against a supplied or provider-acquired snapshot."""
        if config.position_sizing != PositionSizing.EQUAL_WEIGHT:
            raise NotImplementedError(
                "Only equal_weight position sizing is implemented by validation-engine-v1."
            )
        active_snapshot = snapshot or self._fetch_snapshot(config)
        self._validate_snapshot(config, active_snapshot)
        bars = _bars_frame(active_snapshot, config)
        if bars.empty:
            raise ValueError("No in-window price data for the configured universe.")

        signals = self._execute_strategy(config, strategy_code, bars)
        equity_curve, portfolio_values, trades, warnings = self._simulate(
            config, bars, signals
        )
        drawdown_series = compute_drawdown(equity_curve)
        daily_returns = compute_daily_returns(
            equity_curve, initial_capital=config.initial_capital
        )
        return BacktestResult(
            run_id=config.run_id,
            run_kind=config.run_kind,
            config=config,
            equity_curve=tuple(equity_curve),
            drawdown_series=drawdown_series,
            daily_returns=daily_returns,
            portfolio_values=tuple(portfolio_values),
            trades=tuple(trades),
            metrics=compute_metrics(
                equity_curve, trades, initial_capital=config.initial_capital
            ),
            warnings=tuple((*active_snapshot.warnings, *warnings)),
        )

    def run_from_snapshot(
        self,
        config: FrozenBacktestConfig,
        strategy_code: str,
        snapshot: MarketDataSnapshot,
    ) -> BacktestResult:
        """Explicit alias that makes the no-redownload invariant obvious."""
        return self.run(config, strategy_code, snapshot=snapshot)

    def _fetch_snapshot(self, config: FrozenBacktestConfig) -> MarketDataSnapshot:
        if self._provider is None:
            raise ValueError(
                "BacktestEngine needs a snapshot or HistoricalDataProvider."
            )
        return self._provider.fetch(config.market_data, config.universe)

    def _validate_snapshot(
        self, config: FrozenBacktestConfig, snapshot: MarketDataSnapshot
    ) -> None:
        if not _snapshot_can_supply(config, snapshot):
            raise ValueError(
                "MarketDataSnapshot cannot supply the frozen backtest config."
            )

    def _execute_strategy(
        self,
        config: FrozenBacktestConfig,
        strategy_code: str,
        bars: pd.DataFrame,
    ) -> dict[str, dict[date, Signal]]:
        signals: dict[str, dict[date, Signal]] = {}
        for symbol in config.universe:
            symbol_bars = bars[bars["symbol"] == symbol].copy().reset_index(drop=True)
            if symbol_bars.empty:
                continue
            output = execute_signal_function(
                strategy_code,
                symbol_bars[
                    [
                        "date",
                        "open",
                        "high",
                        "low",
                        "close",
                        "adj_close",
                        "volume",
                    ]
                ],
                config.strategy_parameters,
            )
            signals[symbol] = {
                row.date: Signal(str(output.iloc[index]))
                for index, row in symbol_bars.iterrows()
            }
        return signals

    def _simulate(
        self,
        config: FrozenBacktestConfig,
        bars: pd.DataFrame,
        signals: Mapping[str, Mapping[date, Signal]],
    ) -> tuple[list[EquityPoint], list[PortfolioValuePoint], list[Trade], list[str]]:
        """Execute next-open orders without using future prices or global dates."""
        symbol_bars = {
            symbol: group.sort_values("date", kind="stable").reset_index(drop=True)
            for symbol, group in bars.groupby("symbol", sort=False)
        }
        scheduled = _schedule_orders(config, symbol_bars, signals)
        test_dates = sorted(
            {
                item.date
                for item in bars.itertuples()
                if config.start_date <= item.date <= config.end_date
            }
        )
        if not test_dates:
            raise ValueError("No price bars fall in the configured test window.")
        bars_by_date: dict[date, dict[str, object]] = defaultdict(dict)
        for row in bars.itertuples(index=False):
            if config.start_date <= row.date <= config.end_date:
                bars_by_date[row.date][row.symbol] = row

        cash = config.initial_capital
        positions: dict[str, OpenPosition] = {}
        last_prices: dict[str, float] = {}
        trades: list[Trade] = []
        equity_curve: list[EquityPoint] = []
        portfolio_values: list[PortfolioValuePoint] = []
        warnings: list[str] = []

        for current_date in test_dates:
            today = bars_by_date[current_date]
            # Orders are filled at today's open based on a signal from an earlier
            # *symbol-specific* trading date.  Values used for sizing are thus
            # yesterday's marked portfolio, not today's close.
            exits = [
                order
                for order in scheduled.get(current_date, ())
                if order.signal in (Signal.SELL, Signal.COVER)
            ]
            entries = [
                order
                for order in scheduled.get(current_date, ())
                if order.signal in (Signal.BUY, Signal.SHORT)
            ]
            for order in exits:
                position = positions.get(order.symbol)
                if position is None:
                    continue
                if (position.side == Side.LONG and order.signal != Signal.SELL) or (
                    position.side == Side.SHORT and order.signal != Signal.COVER
                ):
                    continue
                row = today.get(order.symbol)
                if row is None:
                    continue
                fill = float(
                    row.close
                    if config.fill_timing == FillTiming.SAME_DAY_CLOSE
                    else row.open
                )
                cash, trade = _close_position(
                    cash, position, fill, current_date, config.fee_per_fill_rate
                )
                positions.pop(order.symbol)
                trades.append(trade)

            for order in entries:
                if order.symbol in positions or len(positions) >= config.max_positions:
                    continue
                if order.signal == Signal.SHORT and not config.allow_short:
                    continue
                row = today.get(order.symbol)
                if row is None:
                    continue
                fill = float(
                    row.close
                    if config.fill_timing == FillTiming.SAME_DAY_CLOSE
                    else row.open
                )
                cash, position = _open_position(
                    cash=cash,
                    positions=positions,
                    last_prices=last_prices,
                    symbol=order.symbol,
                    side=Side.LONG if order.signal == Signal.BUY else Side.SHORT,
                    fill_price=fill,
                    fill_date=current_date,
                    max_positions=config.max_positions,
                    fee_rate=config.fee_per_fill_rate,
                )
                if position is not None:
                    positions[order.symbol] = position

            # Closing prices become observable only after the open fills.
            for symbol, row in today.items():
                last_prices[symbol] = float(row.adj_close)
            accounting = _accounting(current_date, cash, positions, last_prices)
            equity_curve.append(EquityPoint(date=current_date, value=accounting.equity))
            portfolio_values.append(accounting)

        # Terminal close uses the final available in-window close and charges the
        # final fee.  Replace the final end-of-day value to include that cost.
        if positions:
            final_date = test_dates[-1]
            for symbol, position in list(positions.items()):
                price = last_prices.get(symbol, position.entry_price)
                if symbol not in last_prices:
                    warnings.append(
                        f"Forced liquidation for {symbol} used its entry price because no close was available."
                    )
                cash, trade = _close_position(
                    cash, position, price, final_date, config.fee_per_fill_rate
                )
                positions.pop(symbol)
                trades.append(trade)
            final_accounting = _accounting(final_date, cash, positions, last_prices)
            equity_curve[-1] = EquityPoint(
                date=final_date, value=final_accounting.equity
            )
            portfolio_values[-1] = final_accounting

        absent = sorted(set(config.universe) - set(symbol_bars))
        if absent:
            warnings.append("No bars were available for: " + ", ".join(absent))
        return equity_curve, portfolio_values, trades, warnings


def _snapshot_can_supply(
    config: FrozenBacktestConfig, snapshot: MarketDataSnapshot
) -> bool:
    """Check a snapshot can service this run without another download.

    Variants use an identical request. A preregistered subperiod instead uses
    a narrower test window while sharing the original snapshot and its warmup
    history. Provider semantics must still be identical, and the requested
    subperiod must be contained in the acquired window.
    """
    source = snapshot.request
    requested = config.market_data
    same_semantics = (
        source.provider == requested.provider
        and source.interval == requested.interval
        and source.auto_adjust == requested.auto_adjust
        and source.actions == requested.actions
        and source.repair == requested.repair
        and source.prepost == requested.prepost
    )
    return (
        same_semantics
        and source.test_start_date <= requested.test_start_date
        and requested.test_end_date <= source.test_end_date
    )


def _bars_frame(
    snapshot: MarketDataSnapshot, config: FrozenBacktestConfig
) -> pd.DataFrame:
    rows = [
        bar.model_dump()
        for bar in snapshot.bars
        if bar.symbol in config.universe and bar.date <= config.end_date
    ]
    if not rows:
        return pd.DataFrame()
    result = pd.DataFrame(rows)
    result["date"] = pd.to_datetime(result["date"]).dt.date
    return result.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)


def _schedule_orders(
    config: FrozenBacktestConfig,
    symbol_bars: Mapping[str, pd.DataFrame],
    signals: Mapping[str, Mapping[date, Signal]],
) -> dict[date, list[_Order]]:
    scheduled: dict[date, list[_Order]] = defaultdict(list)
    for symbol, frame in symbol_bars.items():
        dates = list(frame["date"])
        for index, signal_date in enumerate(dates):
            if not config.start_date <= signal_date <= config.end_date:
                continue
            signal = signals.get(symbol, {}).get(signal_date, Signal.HOLD)
            if signal == Signal.HOLD:
                continue
            fill_index = index
            if config.fill_timing == FillTiming.NEXT_DAY_OPEN:
                fill_index += 1 + config.execution_delay_trading_days
            if fill_index >= len(dates):
                continue
            fill_date = dates[fill_index]
            if config.start_date <= fill_date <= config.end_date:
                scheduled[fill_date].append(
                    _Order(symbol=symbol, signal=signal, signal_date=signal_date)
                )
    return scheduled


def _open_position(
    *,
    cash: float,
    positions: Mapping[str, OpenPosition],
    last_prices: Mapping[str, float],
    symbol: str,
    side: Side,
    fill_price: float,
    fill_date: date,
    max_positions: int,
    fee_rate: float,
) -> tuple[float, OpenPosition | None]:
    if fill_price <= 0:
        return cash, None
    equity = (
        cash
        + _long_value(positions, last_prices)
        - _short_liability(positions, last_prices)
    )
    target_notional = max(equity, 0.0) / max_positions
    if target_notional <= 0:
        return cash, None
    if side == Side.LONG:
        notional = min(target_notional, cash / (1 + fee_rate))
        if notional <= 0:
            return cash, None
        fee = notional * fee_rate
        cash -= notional + fee
    else:
        notional = target_notional
        fee = notional * fee_rate
        cash += notional - fee
    shares = notional / fill_price
    return cash, OpenPosition(
        symbol=symbol,
        side=side,
        entry_date=fill_date,
        entry_price=fill_price,
        shares=shares,
        entry_notional=notional,
        entry_fee=fee,
    )


def _close_position(
    cash: float,
    position: OpenPosition,
    fill_price: float,
    exit_date: date,
    fee_rate: float,
) -> tuple[float, Trade]:
    notional = position.shares * fill_price
    exit_fee = notional * fee_rate
    if position.side == Side.LONG:
        cash += notional - exit_fee
        pnl = notional - exit_fee - position.entry_notional - position.entry_fee
    else:
        cash -= notional + exit_fee
        pnl = position.entry_notional - position.entry_fee - notional - exit_fee
    return cash, Trade(
        symbol=position.symbol,
        side=position.side,
        entry_date=position.entry_date,
        exit_date=exit_date,
        entry_price=position.entry_price,
        exit_price=fill_price,
        shares=position.shares,
        entry_fee=position.entry_fee,
        exit_fee=exit_fee,
        pnl_amount=pnl,
        pnl_pct=(pnl / position.entry_notional * 100),
        holding_days=(exit_date - position.entry_date).days,
    )


def _accounting(
    current_date: date,
    cash: float,
    positions: Mapping[str, OpenPosition],
    last_prices: Mapping[str, float],
) -> PortfolioValuePoint:
    long_value = _long_value(positions, last_prices)
    short_value = _short_liability(positions, last_prices)
    equity = cash + long_value - short_value
    return PortfolioValuePoint(
        date=current_date,
        cash=cash,
        long_market_value=long_value,
        short_liability=short_value,
        equity=equity,
    )


def _long_value(
    positions: Mapping[str, OpenPosition], last_prices: Mapping[str, float]
) -> float:
    return sum(
        position.shares * last_prices.get(symbol, position.entry_price)
        for symbol, position in positions.items()
        if position.side == Side.LONG
    )


def _short_liability(
    positions: Mapping[str, OpenPosition], last_prices: Mapping[str, float]
) -> float:
    return sum(
        position.shares * last_prices.get(symbol, position.entry_price)
        for symbol, position in positions.items()
        if position.side == Side.SHORT
    )
