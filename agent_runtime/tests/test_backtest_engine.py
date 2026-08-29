"""Phase 1 deterministic backtest tests; no network or model calls."""

from __future__ import annotations

from datetime import date
import math

import numpy as np
import pandas as pd
import pytest

from agent_runtime.backtest import (
    BacktestEngine,
    FrozenBacktestConfig,
    InMemoryHistoricalDataProvider,
    LiquidityModelSpec,
    MarketBar,
    MarketDataRequest,
    MarketDataSnapshot,
    Side,
    Signal,
)
from agent_runtime.backtest.data import (
    YFinanceDataProvider,
    normalize_yfinance_response,
)
from agent_runtime.backtest.sandbox import (
    StrategyExecutionError,
    execute_signal_function,
    validate_code,
)
from agent_runtime.backtest.engine import (
    LiquidityModelError,
    _adverse_fill_price,
    _corwin_schultz_full_spread,
    _estimate_daily_ohlcv_liquidity,
)


def _request() -> MarketDataRequest:
    return MarketDataRequest(
        test_start_date=date(2024, 1, 2),
        test_end_date=date(2024, 1, 8),
        date_selection_rationale="Synthetic completed test window.",
        warmup_trading_days=0,
        auto_adjust=True,
        actions=False,
        repair=False,
        prepost=False,
    )


def _bar(symbol: str, day: date, price: float) -> MarketBar:
    return MarketBar(
        symbol=symbol,
        date=day,
        open=price,
        high=price + 1,
        low=price - 1,
        close=price,
        adj_close=price,
        volume=1_000,
    )


def _config(*symbols: str, allow_short: bool = False) -> FrozenBacktestConfig:
    return FrozenBacktestConfig(
        run_id="synthetic-baseline",
        universe=symbols,
        market_data=_request(),
        initial_capital=1_000,
        max_positions=len(symbols),
        transaction_cost_bps=10,
        allow_short=allow_short,
    )


def _liquidity_model(
    *, spread_multiplier: float = 1.0, impact_coefficient: float = 1.0
) -> LiquidityModelSpec:
    return LiquidityModelSpec(
        lookback_trading_days=20,
        spread_multiplier=spread_multiplier,
        impact_coefficient=impact_coefficient,
        max_participation_rate=0.10,
    )


def _liquidity_history() -> pd.DataFrame:
    closes = np.asarray(
        [100.0 + (index % 5) * 0.75 for index in range(21)], dtype=float
    )
    return pd.DataFrame(
        {
            "adj_close": closes,
            "high": closes * 1.01,
            "low": closes * 0.99,
            "volume": np.asarray(
                [100_000 + index * 1_000 for index in range(21)], dtype=float
            ),
        }
    )


def _liquidity_bars() -> tuple[list[MarketBar], tuple[date, ...]]:
    days = tuple(day.date() for day in pd.bdate_range("2024-01-02", periods=24))
    bars = [
        MarketBar(
            symbol="AAA",
            date=day,
            open=100.0,
                high=103.0,
            low=99.0,
            close=100.0 + (index % 3),
            adj_close=100.0 + (index % 3),
            volume=1_000_000,
        )
        for index, day in enumerate(days)
    ]
    return bars, days


def _liquidity_request(days: tuple[date, ...]) -> MarketDataRequest:
    return MarketDataRequest(
        test_start_date=days[21],
        test_end_date=days[-1],
        date_selection_rationale="Synthetic liquidity-model window.",
        warmup_trading_days=30,
        auto_adjust=True,
        actions=False,
        repair=False,
        prepost=False,
    )


def _liquidity_config(
    days: tuple[date, ...], *, model: LiquidityModelSpec
) -> FrozenBacktestConfig:
    return FrozenBacktestConfig(
        run_id="synthetic-liquidity",
        universe=("AAA",),
        market_data=_liquidity_request(days),
        initial_capital=1_000,
        max_positions=1,
        transaction_cost_bps=10,
        liquidity_model=model,
    )


def _single_symbol_yahoo_response(
    *,
    open_price: float,
    high: float,
    low: float,
    close: float,
    volume: float = 1_000,
    day: str = "2018-05-10",
) -> pd.DataFrame:
    response = pd.DataFrame(
        {
            ("Open", "EFA"): [open_price],
            ("High", "EFA"): [high],
            ("Low", "EFA"): [low],
            ("Close", "EFA"): [close],
            ("Volume", "EFA"): [volume],
        },
        index=pd.DatetimeIndex([day]),
    )
    response.columns = pd.MultiIndex.from_tuples(response.columns)
    return response


BUY_FIRST_DAY = """\
def generate_signals(data, parameters):
    signals = pd.Series(["HOLD"] * len(data), index=data.index)
    signals.iloc[0] = "BUY"
    return signals
"""

BUY_AFTER_LIQUIDITY_WARMUP = """\
def generate_signals(data, parameters):
    signals = pd.Series(["HOLD"] * len(data), index=data.index)
    if len(signals) >= 22:
        signals.iloc[21] = "BUY"
    return signals
"""


class TestBacktestEngine:
    def test_in_memory_provider_runs_once_and_result_is_deterministic(self):
        bars = [
            _bar("AAA", date(2024, 1, 2), 100),
            _bar("AAA", date(2024, 1, 3), 100),
            _bar("AAA", date(2024, 1, 4), 110),
            _bar("AAA", date(2024, 1, 5), 110),
            _bar("AAA", date(2024, 1, 8), 110),
        ]
        provider = InMemoryHistoricalDataProvider(bars)
        result = BacktestEngine(provider).run(_config("AAA"), BUY_FIRST_DAY)

        assert provider.fetch_count == 1
        assert result.metrics.total_return_pct > 0
        assert result.trades[0].side == Side.LONG
        assert result.trades[0].entry_date == date(2024, 1, 3)
        assert result.trades[0].exit_date == date(2024, 1, 8)
        assert len(result.daily_returns) == len(result.equity_curve)

    def test_final_forced_liquidation_includes_final_fee_and_accounting_balances(self):
        bars = [
            _bar("AAA", date(2024, 1, 2), 100),
            _bar("AAA", date(2024, 1, 3), 100),
            _bar("AAA", date(2024, 1, 4), 100),
            _bar("AAA", date(2024, 1, 5), 100),
            _bar("AAA", date(2024, 1, 8), 100),
        ]
        snapshot = MarketDataSnapshot.from_bars(request=_request(), bars=bars)
        result = BacktestEngine().run(_config("AAA"), BUY_FIRST_DAY, snapshot=snapshot)

        assert result.equity_curve[-1].value < 1_000
        assert result.portfolio_values[-1].equity == pytest.approx(
            result.equity_curve[-1].value
        )
        assert result.trades[0].entry_fee > 0
        assert result.trades[0].exit_fee > 0
        for point in result.portfolio_values:
            assert point.equity == pytest.approx(
                point.cash + point.long_market_value - point.short_liability
            )

    def test_next_open_uses_the_next_trading_day_for_that_symbol(self):
        bars = [
            _bar("AAA", date(2024, 1, 2), 100),
            _bar("AAA", date(2024, 1, 3), 100),
            _bar("AAA", date(2024, 1, 4), 100),
            _bar("AAA", date(2024, 1, 5), 100),
            _bar("AAA", date(2024, 1, 8), 100),
            _bar("BBB", date(2024, 1, 2), 100),
            _bar("BBB", date(2024, 1, 4), 100),
            _bar("BBB", date(2024, 1, 5), 100),
            _bar("BBB", date(2024, 1, 8), 100),
        ]
        code = """\
def generate_signals(data, parameters):
    signals = pd.Series(["HOLD"] * len(data), index=data.index)
    signals.iloc[0] = "BUY"
    return signals
"""
        config = _config("BBB")
        result = BacktestEngine().run(
            config,
            code,
            snapshot=MarketDataSnapshot.from_bars(
                request=_request(), bars=[bar for bar in bars if bar.symbol == "BBB"]
            ),
        )

        assert result.trades[0].entry_date == date(2024, 1, 4)

    def test_short_entry_cover_and_fees_follow_the_cash_accounting_identity(self):
        bars = [
            _bar("AAA", date(2024, 1, 2), 100),
            _bar("AAA", date(2024, 1, 3), 100),
            _bar("AAA", date(2024, 1, 4), 90),
            _bar("AAA", date(2024, 1, 5), 90),
            _bar("AAA", date(2024, 1, 8), 90),
        ]
        code = """\
def generate_signals(data, parameters):
    signals = pd.Series(["HOLD"] * len(data), index=data.index)
    signals.iloc[0] = "SHORT"
    if len(data) > 1:
        signals.iloc[1] = "COVER"
    return signals
"""
        result = BacktestEngine().run(
            _config("AAA", allow_short=True),
            code,
            snapshot=MarketDataSnapshot.from_bars(request=_request(), bars=bars),
        )

        trade = result.trades[0]
        assert trade.side == Side.SHORT
        assert trade.entry_date == date(2024, 1, 3)
        assert trade.exit_date == date(2024, 1, 4)
        assert trade.pnl_amount == pytest.approx(99.05)
        assert result.equity_curve[-1].value == pytest.approx(1_099.05)


class TestDailyOhlcvLiquidityModel:
    def test_corwin_schultz_adv_volatility_participation_and_impact_match_hand_calculation(
        self,
    ):
        history = _liquidity_history()
        model = _liquidity_model()
        order_notional = 10_000.0

        estimate = _estimate_daily_ohlcv_liquidity(history, model, order_notional)

        highs = history["high"].to_numpy(dtype=float)
        lows = history["low"].to_numpy(dtype=float)
        closes = history["adj_close"].to_numpy(dtype=float)
        denominator = 3 - 2 * math.sqrt(2)
        full_spreads = []
        for index in range(1, 21):
            beta = math.log(highs[index - 1] / lows[index - 1]) ** 2 + math.log(
                highs[index] / lows[index]
            ) ** 2
            gamma = math.log(
                max(highs[index - 1], highs[index])
                / min(lows[index - 1], lows[index])
            ) ** 2
            alpha = (
                (math.sqrt(2 * beta) - math.sqrt(beta)) / denominator
                - math.sqrt(gamma / denominator)
            )
            full_spreads.append(max(0.0, 2 * math.tanh(alpha / 2)))
        expected_adv = float(np.median(closes[-20:] * history["volume"].to_numpy()[-20:]))
        expected_volatility = float(np.std(np.log(closes[1:] / closes[:-1]), ddof=1))
        expected_participation = order_notional / expected_adv
        expected_spread_rate = float(np.median(full_spreads)) / 2
        expected_impact_rate = expected_volatility * math.sqrt(expected_participation)

        assert estimate.lagged_adv_dollars == pytest.approx(expected_adv)
        assert estimate.daily_volatility == pytest.approx(expected_volatility)
        assert estimate.participation_rate == pytest.approx(expected_participation)
        assert estimate.spread_rate == pytest.approx(expected_spread_rate)
        assert estimate.impact_rate == pytest.approx(expected_impact_rate)
        assert estimate.total_adverse_rate == pytest.approx(
            expected_spread_rate + expected_impact_rate
        )
        assert _corwin_schultz_full_spread(
            high_one=101.0, low_one=99.0, high_two=150.0, low_two=149.0
        ) == 0.0

    def test_estimate_is_strictly_lagged_and_adverse_prices_follow_direction(self):
        bars, days = _liquidity_bars()
        config = _liquidity_config(days, model=_liquidity_model())
        snapshot = MarketDataSnapshot.from_bars(
            request=_liquidity_request(days), bars=bars
        )
        original = BacktestEngine().run(
            config, BUY_AFTER_LIQUIDITY_WARMUP, snapshot=snapshot
        )

        changed_bars = [
            bar.model_copy(
                update={
                    "high": 200.0,
                    "low": 80.0,
                    "close": 150.0,
                    "adj_close": 150.0,
                    "volume": 2_000_000,
                }
            )
            if bar.date in {days[22], days[23]}
            else bar
            for bar in bars
        ]
        changed = BacktestEngine().run(
            config,
            BUY_AFTER_LIQUIDITY_WARMUP,
            snapshot=MarketDataSnapshot.from_bars(
                request=_liquidity_request(days), bars=changed_bars
            ),
        )

        entry = original.trades[0].entry_execution
        assert entry is not None
        assert entry == changed.trades[0].entry_execution
        assert original.trades[0].entry_price == pytest.approx(entry.executed_price)
        direction_estimate = _estimate_daily_ohlcv_liquidity(
            _liquidity_history(), _liquidity_model(), order_notional=10_000.0
        )
        assert _adverse_fill_price(100.0, Signal.BUY, direction_estimate) > 100.0
        assert _adverse_fill_price(100.0, Signal.COVER, direction_estimate) > 100.0
        assert _adverse_fill_price(100.0, Signal.SELL, direction_estimate) < 100.0
        assert _adverse_fill_price(100.0, Signal.SHORT, direction_estimate) < 100.0
        exit_execution = original.trades[0].exit_execution
        assert exit_execution is not None
        assert exit_execution.executed_price < exit_execution.reference_price

    def test_double_liquidity_stress_increases_drag_and_keeps_fees_separate(self):
        bars, days = _liquidity_bars()
        snapshot = MarketDataSnapshot.from_bars(
            request=_liquidity_request(days), bars=bars
        )
        baseline_config = _liquidity_config(days, model=_liquidity_model())
        stress_config = baseline_config.model_copy(
            update={
                "run_id": "synthetic-liquidity-stress",
                "liquidity_model": _liquidity_model(
                    spread_multiplier=2.0, impact_coefficient=2.0
                ),
            }
        )

        baseline = BacktestEngine().run(
            baseline_config, BUY_AFTER_LIQUIDITY_WARMUP, snapshot=snapshot
        )
        stress = BacktestEngine().run(
            stress_config, BUY_AFTER_LIQUIDITY_WARMUP, snapshot=snapshot
        )
        repeated = BacktestEngine().run(
            baseline_config, BUY_AFTER_LIQUIDITY_WARMUP, snapshot=snapshot
        )

        baseline_trade = baseline.trades[0]
        stress_trade = stress.trades[0]
        assert baseline == repeated
        assert stress.metrics.total_return_pct < baseline.metrics.total_return_pct
        assert stress_trade.entry_execution is not None
        assert baseline_trade.entry_execution is not None
        assert stress_trade.entry_execution.spread_rate == pytest.approx(
            baseline_trade.entry_execution.spread_rate * 2
        )
        assert stress_trade.entry_execution.impact_rate == pytest.approx(
            baseline_trade.entry_execution.impact_rate * 2
        )
        assert baseline_trade.entry_fee == pytest.approx(
            baseline_trade.entry_price
            * baseline_trade.shares
            * baseline_config.fee_per_fill_rate
        )
        assert baseline_trade.exit_fee == pytest.approx(
            baseline_trade.exit_price
            * baseline_trade.shares
            * baseline_config.fee_per_fill_rate
        )

    def test_invalid_liquidity_inputs_fail_without_a_fill_fallback(self):
        history = _liquidity_history()
        model = _liquidity_model()

        with pytest.raises(LiquidityModelError, match="positive volume"):
            _estimate_daily_ohlcv_liquidity(
                history.assign(volume=0.0), model, order_notional=10_000.0
            )
        with pytest.raises(LiquidityModelError, match="participation"):
            _estimate_daily_ohlcv_liquidity(history, model, order_notional=1e12)
        with pytest.raises(LiquidityModelError, match="non-positive sell fill"):
            _estimate_daily_ohlcv_liquidity(
                history.assign(high=10_000.0, low=1.0),
                _liquidity_model(spread_multiplier=10.0),
                order_notional=10_000.0,
            )


class TestStrategySafety:
    def test_trivial_signal_executes_in_child_process(self):
        code = """\
def generate_signals(data, parameters):
    return data["close"].gt(0)
"""

        signals = execute_signal_function(
            code,
            pd.DataFrame({"close": [100.0, 101.0]}),
            {},
        )

        assert signals.tolist() == ["BUY", "BUY"]

    def test_static_checks_reject_obvious_future_lookups(self):
        code = """\
def generate_signals(data, parameters):
    return data["close"].shift(-1).gt(data["close"])
"""
        assert any("Negative shift" in violation for violation in validate_code(code))

    def test_prefix_invariance_rejects_indirect_future_dependency(self):
        bars = [
            _bar("AAA", date(2024, 1, 2), 100),
            _bar("AAA", date(2024, 1, 3), 101),
            _bar("AAA", date(2024, 1, 4), 102),
            _bar("AAA", date(2024, 1, 5), 103),
            _bar("AAA", date(2024, 1, 8), 104),
        ]
        code = """\
def generate_signals(data, parameters):
    future_dependent = data["close"].mean() > 101
    return pd.Series([future_dependent] * len(data), index=data.index)
"""
        snapshot = MarketDataSnapshot.from_bars(request=_request(), bars=bars)
        with pytest.raises(StrategyExecutionError, match="prefix-invariant"):
            BacktestEngine().run(_config("AAA"), code, snapshot=snapshot)


class TestYahooNormalization:
    def test_near_boundary_adjusted_efa_close_is_canonicalized(self):
        high = 55.316726684570305
        bars, warnings = normalize_yfinance_response(
            _single_symbol_yahoo_response(
                open_price=55.13125144108698,
                high=high,
                low=55.03079010617337,
                close=55.31672668457031,
                volume=18_107_500,
            ),
            symbols=["EFA"],
            auto_adjust=True,
        )

        assert bars[0].close == high
        assert bars[0].adj_close == high
        assert warnings == []

    def test_materially_invalid_yahoo_bar_still_fails_validation(self):
        with pytest.raises(ValueError, match="market-bar close must fall within low/high"):
            normalize_yfinance_response(
                _single_symbol_yahoo_response(
                    open_price=100.0,
                    high=101.0,
                    low=99.0,
                    close=101.01,
                ),
                symbols=["EFA"],
                auto_adjust=True,
            )

    def test_normalization_and_hash_are_stable_despite_column_order(self):
        index = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])
        first = pd.DataFrame(
            {
                ("Close", "AAA"): [100, 101],
                ("Open", "AAA"): [99, 100],
                ("High", "AAA"): [101, 102],
                ("Low", "AAA"): [98, 99],
                ("Volume", "AAA"): [1_000, 1_100],
            },
            index=index,
        )
        second = first.loc[:, list(reversed(first.columns))]
        first.columns = pd.MultiIndex.from_tuples(first.columns)
        second.columns = pd.MultiIndex.from_tuples(second.columns)

        bars_a, _ = normalize_yfinance_response(
            first, symbols=["AAA"], auto_adjust=True
        )
        bars_b, _ = normalize_yfinance_response(
            second, symbols=["AAA"], auto_adjust=True
        )
        snapshot_a = MarketDataSnapshot.from_bars(request=_request(), bars=bars_a)
        snapshot_b = MarketDataSnapshot.from_bars(request=_request(), bars=bars_b)

        assert bars_a == bars_b
        assert snapshot_a.data_hash == snapshot_b.data_hash
        assert bars_a[0].adj_close == bars_a[0].close

    def test_yahoo_adapter_acquires_the_union_in_one_request(self, monkeypatch):
        index = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])
        columns = pd.MultiIndex.from_tuples(
            [
                (field, symbol)
                for symbol in ("AAA", "SPY")
                for field in ("Open", "High", "Low", "Close", "Volume")
            ]
        )
        response = pd.DataFrame(
            [[100, 101, 99, 100, 1_000] * 2, [101, 102, 100, 101, 1_100] * 2],
            columns=columns,
            index=index,
        )
        calls: list[dict] = []

        def fake_download(**kwargs):
            calls.append(kwargs)
            return response

        monkeypatch.setattr("agent_runtime.backtest.data.yf.download", fake_download)
        snapshot = YFinanceDataProvider(timeout_seconds=7.5).fetch(
            _request(), ["AAA", "SPY"]
        )

        assert len(calls) == 1
        assert calls[0]["tickers"] == ["AAA", "SPY"]
        assert calls[0]["end"] == "2024-01-09"
        assert calls[0]["auto_adjust"] is True
        assert calls[0]["actions"] is False
        assert calls[0]["repair"] is False
        assert calls[0]["prepost"] is False
        assert calls[0]["threads"] is False
        assert calls[0]["progress"] is False
        assert calls[0]["timeout"] == 7.5
        assert {bar.symbol for bar in snapshot.bars} == {"AAA", "SPY"}
