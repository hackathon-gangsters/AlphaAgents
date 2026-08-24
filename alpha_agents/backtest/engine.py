"""Core backtest engine — portfolio simulation over historical price data."""

from __future__ import annotations

import logging

import pandas as pd

from alpha_agents.backtest.models import (
    BacktestResult,
    OpenPosition,
    Side,
    Signal,
    StrategyConfig,
    TimeSeriesPoint,
    Trade,
)
from alpha_agents.backtest.sandbox import execute_signal_function
from alpha_agents.backtest.utils import (
    allocate,
    build_price_lookup,
    compute_drawdown,
    compute_metrics,
    fill_price,
    get_price,
    mark_to_market,
    parse_date,
)
from alpha_agents.data.query import DataQueryWrapper

logger = logging.getLogger(__name__)

INITIAL_CAPITAL = 100_000.0


class BacktestEngine:
    """Day-by-day portfolio simulation engine.

    Takes a StrategyConfig (with generated_code already populated),
    loads price data, executes the signal function per symbol, and
    simulates a long/short portfolio.
    """

    def __init__(self, query: DataQueryWrapper | None = None) -> None:
        self._query = query or DataQueryWrapper()

    def run(self, config: StrategyConfig) -> BacktestResult:
        bars = self._load_bars(config)
        if bars.empty:
            raise ValueError("No price data for the given universe and date range.")

        signals_map = self._execute_strategy(config, bars)
        equity_curve, trades = self._simulate(config, bars, signals_map)
        drawdown_series = compute_drawdown(equity_curve)
        metrics = compute_metrics(equity_curve, trades)

        return BacktestResult(
            config=config,
            equity_curve=equity_curve,
            drawdown_series=drawdown_series,
            trades=trades,
            metrics=metrics,
        )

    def _load_bars(self, config: StrategyConfig) -> pd.DataFrame:
        return self._query.get_bars(
            config.universe,
            config.start_date.isoformat(),
            config.end_date.isoformat(),
        )

    def _execute_strategy(
        self, config: StrategyConfig, bars: pd.DataFrame
    ) -> dict[str, dict[str, Signal]]:
        """Execute the strategy code per symbol, return {symbol: {date_str: Signal}}."""
        signals_map: dict[str, dict[str, Signal]] = {}
        for symbol in config.universe:
            symbol_df = bars[bars["symbol"] == symbol].copy().reset_index(drop=True)
            if symbol_df.empty:
                logger.warning("No price data for %s, skipping", symbol)
                continue

            signal_series = execute_signal_function(config.generated_code, symbol_df)
            signals_map[symbol] = {
                str(row["date"]): Signal(str(signal_series.iloc[i]))
                for i, (_, row) in enumerate(symbol_df.iterrows())
            }

        return signals_map

    # ------------------------------------------------------------------
    # Portfolio simulation
    # ------------------------------------------------------------------

    def _simulate(
        self,
        config: StrategyConfig,
        bars: pd.DataFrame,
        signals_map: dict[str, dict[str, Signal]],
    ) -> tuple[list[TimeSeriesPoint], list[Trade]]:
        cash = INITIAL_CAPITAL
        positions: dict[str, OpenPosition] = {}
        trades: list[Trade] = []
        equity_curve: list[TimeSeriesPoint] = []
        half_fee = config.trading_fee_pct / 2

        price_lookup = build_price_lookup(bars)
        all_dates = sorted(bars["date"].unique())

        for i, date_str in enumerate(all_dates):
            current_date = parse_date(date_str)
            next_date_str = all_dates[i + 1] if i + 1 < len(all_dates) else None

            # --- Phase 1: Close positions (COVER shorts, then SELL longs) ---
            for symbol in list(positions.keys()):
                pos = positions[symbol]
                signal = signals_map.get(symbol, {}).get(date_str, Signal.HOLD)

                if pos.side == Side.SHORT and signal == Signal.COVER:
                    fp = fill_price(
                        price_lookup,
                        symbol,
                        config.fill_timing,
                        date_str,
                        next_date_str,
                    )
                    if fp is None:
                        continue
                    positions.pop(symbol)
                    cost_to_cover = pos.shares * fp * (1 + half_fee)
                    cash -= cost_to_cover
                    pnl_pct = (pos.cost_basis - cost_to_cover) / pos.cost_basis * 100
                    trades.append(
                        Trade(
                            symbol=symbol,
                            side=Side.SHORT,
                            entry_date=pos.entry_date,
                            exit_date=current_date,
                            entry_price=pos.entry_price,
                            exit_price=fp,
                            pnl_pct=round(pnl_pct, 4),
                            holding_days=(current_date - pos.entry_date).days,
                        )
                    )

                elif pos.side == Side.LONG and signal == Signal.SELL:
                    fp = fill_price(
                        price_lookup,
                        symbol,
                        config.fill_timing,
                        date_str,
                        next_date_str,
                    )
                    if fp is None:
                        continue
                    positions.pop(symbol)
                    net_proceeds = pos.shares * fp * (1 - half_fee)
                    cash += net_proceeds
                    pnl_pct = (net_proceeds - pos.cost_basis) / pos.cost_basis * 100
                    trades.append(
                        Trade(
                            symbol=symbol,
                            side=Side.LONG,
                            entry_date=pos.entry_date,
                            exit_date=current_date,
                            entry_price=pos.entry_price,
                            exit_price=fp,
                            pnl_pct=round(pnl_pct, 4),
                            holding_days=(current_date - pos.entry_date).days,
                        )
                    )

            # --- Phase 2: Open positions (SHORT, then BUY) ---
            for symbol in config.universe:
                if symbol in positions or len(positions) >= config.max_positions:
                    continue

                signal = signals_map.get(symbol, {}).get(date_str, Signal.HOLD)

                if signal == Signal.SHORT:
                    fp = fill_price(
                        price_lookup,
                        symbol,
                        config.fill_timing,
                        date_str,
                        next_date_str,
                    )
                    if fp is None or fp <= 0:
                        continue
                    allocation = allocate(
                        config.position_sizing,
                        cash,
                        positions,
                        price_lookup,
                        date_str,
                        config.max_positions,
                    )
                    if allocation <= 0:
                        continue
                    fee = allocation * half_fee
                    shares = (allocation - fee) / fp
                    cash += allocation - fee
                    positions[symbol] = OpenPosition(
                        symbol=symbol,
                        side=Side.SHORT,
                        entry_date=current_date,
                        entry_price=fp,
                        shares=shares,
                        cost_basis=allocation,
                    )

                elif signal == Signal.BUY:
                    fp = fill_price(
                        price_lookup,
                        symbol,
                        config.fill_timing,
                        date_str,
                        next_date_str,
                    )
                    if fp is None or fp <= 0:
                        continue
                    allocation = allocate(
                        config.position_sizing,
                        cash,
                        positions,
                        price_lookup,
                        date_str,
                        config.max_positions,
                    )
                    if allocation <= 0:
                        continue
                    fee = allocation * half_fee
                    shares = (allocation - fee) / fp
                    cash -= allocation
                    positions[symbol] = OpenPosition(
                        symbol=symbol,
                        side=Side.LONG,
                        entry_date=current_date,
                        entry_price=fp,
                        shares=shares,
                        cost_basis=allocation,
                    )

            # Record daily equity
            mtm = mark_to_market(positions, price_lookup, date_str)
            equity_curve.append(
                TimeSeriesPoint(date=current_date, value=round(cash + mtm, 2))
            )

        # --- Force-close remaining positions ---
        if positions and all_dates:
            last_date = parse_date(all_dates[-1])
            for symbol in list(positions.keys()):
                pos = positions.pop(symbol)
                price = get_price(price_lookup, symbol, all_dates[-1], "adj_close")
                close_price = price if price is not None else pos.entry_price

                if pos.side == Side.LONG:
                    net_proceeds = pos.shares * close_price * (1 - half_fee)
                    cash += net_proceeds
                    pnl_pct = (net_proceeds - pos.cost_basis) / pos.cost_basis * 100
                else:
                    cost_to_cover = pos.shares * close_price * (1 + half_fee)
                    cash -= cost_to_cover
                    pnl_pct = (pos.cost_basis - cost_to_cover) / pos.cost_basis * 100

                trades.append(
                    Trade(
                        symbol=symbol,
                        side=pos.side,
                        entry_date=pos.entry_date,
                        exit_date=last_date,
                        entry_price=pos.entry_price,
                        exit_price=close_price,
                        pnl_pct=round(pnl_pct, 4),
                        holding_days=(last_date - pos.entry_date).days,
                    )
                )

        return equity_curve, trades
