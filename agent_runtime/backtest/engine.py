"""Day-by-day deterministic portfolio simulation over a frozen bar snapshot."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
import math

import numpy as np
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
    FillExecution,
    FillTiming,
    FrozenBacktestConfig,
    LiquidityModelSpec,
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


@dataclass(frozen=True)
class _LiquidityEstimate:
    """Internal estimate that becomes a typed fill diagnostic after sizing."""

    spread_rate: float
    impact_rate: float
    lagged_adv_dollars: float
    daily_volatility: float
    participation_rate: float

    @property
    def total_adverse_rate(self) -> float:
        return self.spread_rate + self.impact_rate

    def fill_execution(
        self, *, reference_price: float, executed_price: float, shares: float
    ) -> FillExecution:
        reference_notional = reference_price * shares
        return FillExecution(
            reference_price=reference_price,
            executed_price=executed_price,
            spread_rate=self.spread_rate,
            impact_rate=self.impact_rate,
            total_adverse_rate=self.total_adverse_rate,
            reference_notional=reference_notional,
            spread_cost_amount=reference_notional * self.spread_rate,
            impact_cost_amount=reference_notional * self.impact_rate,
            lagged_adv_dollars=self.lagged_adv_dollars,
            daily_volatility=self.daily_volatility,
            participation_rate=self.participation_rate,
        )


class LiquidityModelError(ValueError):
    """The frozen daily-bar liquidity model cannot support a requested fill."""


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
                "Only equal_weight position sizing is implemented by validation-engine-v2."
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
                reference_price = float(
                    row.close
                    if config.fill_timing == FillTiming.SAME_DAY_CLOSE
                    else row.open
                )
                estimate = _liquidity_estimate(
                    config,
                    symbol_bars[order.symbol],
                    fill_date=current_date,
                    reference_price=reference_price,
                    order_notional=position.shares * reference_price,
                )
                fill = _adverse_fill_price(reference_price, order.signal, estimate)
                exit_execution = (
                    estimate.fill_execution(
                        reference_price=reference_price,
                        executed_price=fill,
                        shares=position.shares,
                    )
                    if estimate is not None
                    else None
                )
                cash, trade = _close_position(
                    cash,
                    position,
                    fill,
                    current_date,
                    config.fee_per_fill_rate,
                    exit_execution=exit_execution,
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
                reference_price = float(
                    row.close
                    if config.fill_timing == FillTiming.SAME_DAY_CLOSE
                    else row.open
                )
                side = Side.LONG if order.signal == Signal.BUY else Side.SHORT
                target_notional = _entry_target_notional(
                    cash=cash,
                    positions=positions,
                    last_prices=last_prices,
                    side=side,
                    max_positions=config.max_positions,
                    fee_rate=config.fee_per_fill_rate,
                )
                if target_notional <= 0:
                    continue
                estimate = _liquidity_estimate(
                    config,
                    symbol_bars[order.symbol],
                    fill_date=current_date,
                    reference_price=reference_price,
                    order_notional=target_notional,
                )
                fill = _adverse_fill_price(reference_price, order.signal, estimate)
                cash, position = _open_position(
                    cash=cash,
                    positions=positions,
                    last_prices=last_prices,
                    symbol=order.symbol,
                    side=side,
                    fill_price=fill,
                    fill_date=current_date,
                    max_positions=config.max_positions,
                    fee_rate=config.fee_per_fill_rate,
                    target_notional=target_notional,
                )
                if position is not None:
                    if estimate is not None:
                        position = position.model_copy(
                            update={
                                "entry_execution": estimate.fill_execution(
                                    reference_price=reference_price,
                                    executed_price=fill,
                                    shares=position.shares,
                                )
                            }
                        )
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
                estimate = _liquidity_estimate(
                    config,
                    symbol_bars[symbol],
                    fill_date=final_date,
                    reference_price=price,
                    order_notional=position.shares * price,
                )
                signal = Signal.SELL if position.side == Side.LONG else Signal.COVER
                fill = _adverse_fill_price(price, signal, estimate)
                exit_execution = (
                    estimate.fill_execution(
                        reference_price=price,
                        executed_price=fill,
                        shares=position.shares,
                    )
                    if estimate is not None
                    else None
                )
                cash, trade = _close_position(
                    cash,
                    position,
                    fill,
                    final_date,
                    config.fee_per_fill_rate,
                    exit_execution=exit_execution,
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
    target_notional: float | None = None,
) -> tuple[float, OpenPosition | None]:
    if fill_price <= 0:
        return cash, None
    planned_notional = (
        _entry_target_notional(
            cash=cash,
            positions=positions,
            last_prices=last_prices,
            side=side,
            max_positions=max_positions,
            fee_rate=fee_rate,
        )
        if target_notional is None
        else target_notional
    )
    if planned_notional <= 0:
        return cash, None
    if side == Side.LONG:
        notional = min(planned_notional, cash / (1 + fee_rate))
        if notional <= 0:
            return cash, None
        fee = notional * fee_rate
        cash -= notional + fee
    else:
        notional = planned_notional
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
    *,
    exit_execution: FillExecution | None = None,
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
        entry_execution=position.entry_execution,
        exit_execution=exit_execution,
        pnl_amount=pnl,
        pnl_pct=(pnl / position.entry_notional * 100),
        holding_days=(exit_date - position.entry_date).days,
    )


def _entry_target_notional(
    *,
    cash: float,
    positions: Mapping[str, OpenPosition],
    last_prices: Mapping[str, float],
    side: Side,
    max_positions: int,
    fee_rate: float,
) -> float:
    """Return the intended pre-slippage notional for one new position."""
    equity = cash + _long_value(positions, last_prices) - _short_liability(
        positions, last_prices
    )
    target_notional = max(equity, 0.0) / max_positions
    if side == Side.LONG:
        return min(target_notional, cash / (1 + fee_rate))
    return target_notional


def _adverse_fill_price(
    reference_price: float, signal: Signal, estimate: _LiquidityEstimate | None
) -> float:
    if estimate is None:
        return reference_price
    if signal in (Signal.BUY, Signal.COVER):
        fill = reference_price * (1 + estimate.total_adverse_rate)
    else:
        fill = reference_price * (1 - estimate.total_adverse_rate)
    if not math.isfinite(fill) or fill <= 0:
        raise LiquidityModelError("liquidity-adjusted fill price must be positive")
    return fill


def _liquidity_estimate(
    config: FrozenBacktestConfig,
    symbol_bars: pd.DataFrame,
    *,
    fill_date: date,
    reference_price: float,
    order_notional: float,
) -> _LiquidityEstimate | None:
    """Estimate daily-bar execution drag using only bars completed before a fill."""
    model = config.liquidity_model
    if model is None:
        return None
    if not math.isfinite(reference_price) or reference_price <= 0:
        raise LiquidityModelError("reference fill price must be positive and finite")
    if not math.isfinite(order_notional) or order_notional <= 0:
        raise LiquidityModelError("order notional must be positive and finite")

    history = symbol_bars[symbol_bars["date"] < fill_date].tail(
        model.lookback_trading_days + 1
    )
    required_bars = model.lookback_trading_days + 1
    if len(history) != required_bars:
        raise LiquidityModelError(
            "liquidity model requires "
            f"{required_bars} completed bars before the fill date for "
            f"{symbol_bars.iloc[0]['symbol']}"
        )
    return _estimate_daily_ohlcv_liquidity(history, model, order_notional)


def _estimate_daily_ohlcv_liquidity(
    history: pd.DataFrame,
    model: LiquidityModelSpec,
    order_notional: float,
) -> _LiquidityEstimate:
    """Calculate one Corwin-Schultz spread and square-root impact estimate."""
    lookback = model.lookback_trading_days
    closes = history["adj_close"].to_numpy(dtype=float)
    highs = history["high"].to_numpy(dtype=float)
    lows = history["low"].to_numpy(dtype=float)
    volumes = history["volume"].to_numpy(dtype=float)
    if not (
        np.isfinite(closes).all()
        and np.isfinite(highs).all()
        and np.isfinite(lows).all()
        and np.isfinite(volumes).all()
    ):
        raise LiquidityModelError("liquidity model history must be finite")
    if (closes <= 0).any() or (highs <= 0).any() or (lows <= 0).any():
        raise LiquidityModelError("liquidity model prices must be positive")
    recent_volumes = volumes[-lookback:]
    if (recent_volumes <= 0).any():
        raise LiquidityModelError(
            "liquidity model requires positive volume for every lagged observation"
        )

    dollar_volumes = closes[-lookback:] * recent_volumes
    if not np.isfinite(dollar_volumes).all() or (dollar_volumes <= 0).any():
        raise LiquidityModelError("lagged dollar volume must be positive and finite")
    lagged_adv_dollars = float(np.median(dollar_volumes))
    log_returns = np.log(closes[1:] / closes[:-1])
    daily_volatility = float(np.std(log_returns, ddof=1))
    if not math.isfinite(daily_volatility) or daily_volatility < 0:
        raise LiquidityModelError("lagged daily volatility must be finite")

    full_spreads = [
        _corwin_schultz_full_spread(
            high_one=highs[index - 1],
            low_one=lows[index - 1],
            high_two=highs[index],
            low_two=lows[index],
        )
        for index in range(1, lookback + 1)
    ]
    median_full_spread = float(np.median(full_spreads))
    participation_rate = order_notional / lagged_adv_dollars
    if participation_rate > model.max_participation_rate:
        raise LiquidityModelError(
            "order participation exceeds the frozen liquidity-model limit: "
            f"{participation_rate:.8f} > {model.max_participation_rate:.8f}"
        )
    spread_rate = model.spread_multiplier * median_full_spread / 2
    impact_rate = (
        model.impact_coefficient
        * daily_volatility
        * math.sqrt(participation_rate)
    )
    total_adverse_rate = spread_rate + impact_rate
    if not math.isfinite(total_adverse_rate) or total_adverse_rate < 0:
        raise LiquidityModelError("liquidity model produced an invalid adverse rate")
    if total_adverse_rate >= 1:
        raise LiquidityModelError("liquidity model produced a non-positive sell fill")
    return _LiquidityEstimate(
        spread_rate=spread_rate,
        impact_rate=impact_rate,
        lagged_adv_dollars=lagged_adv_dollars,
        daily_volatility=daily_volatility,
        participation_rate=participation_rate,
    )


def _corwin_schultz_full_spread(
    *, high_one: float, low_one: float, high_two: float, low_two: float
) -> float:
    """Return the non-negative two-day Corwin-Schultz full-spread estimate."""
    denominator = 3 - 2 * math.sqrt(2)
    beta = math.log(high_one / low_one) ** 2 + math.log(high_two / low_two) ** 2
    gamma = math.log(max(high_one, high_two) / min(low_one, low_two)) ** 2
    alpha = (
        (math.sqrt(2 * beta) - math.sqrt(beta)) / denominator
        - math.sqrt(gamma / denominator)
    )
    if not math.isfinite(alpha):
        raise LiquidityModelError("Corwin-Schultz spread estimate must be finite")
    if alpha <= 0:
        return 0.0
    return 2 * math.tanh(alpha / 2)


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
