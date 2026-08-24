"""Integration tests for BacktestEngine — uses real parquet data."""

import datetime

import pytest

from alpha_agents.backtest.engine import BacktestEngine
from alpha_agents.backtest.models import (
    BacktestResult,
    FillTiming,
    StrategyConfig,
)

SMA_CROSSOVER_CODE = """
def generate_signals(data):
    sma20 = data["adj_close"].rolling(20).mean()
    sma50 = data["adj_close"].rolling(50).mean()
    signals = ["HOLD"] * len(data)
    for i in range(1, len(data)):
        if sma20.iloc[i] > sma50.iloc[i] and sma20.iloc[i-1] <= sma50.iloc[i-1]:
            signals[i] = "BUY"
        elif sma20.iloc[i] < sma50.iloc[i] and sma20.iloc[i-1] >= sma50.iloc[i-1]:
            signals[i] = "SELL"
    return pd.Series(signals, index=data.index)
"""


@pytest.fixture(scope="module")
def engine(query):
    return BacktestEngine(query=query)


@pytest.fixture(scope="module")
def sma_config() -> StrategyConfig:
    return StrategyConfig(
        universe=["AAPL", "MSFT", "GOOG"],
        start_date=datetime.date(2015, 1, 1),
        end_date=datetime.date(2015, 12, 31),
        entry_rule="SMA(20) crosses above SMA(50)",
        exit_rule="SMA(20) crosses below SMA(50)",
        max_positions=3,
        fill_timing=FillTiming.NEXT_DAY_OPEN,
        generated_code=SMA_CROSSOVER_CODE,
    )


@pytest.fixture(scope="module")
def result(engine, sma_config) -> BacktestResult:
    return engine.run(sma_config)


class TestEngineProducesResult:
    def test_returns_backtest_result(self, result):
        assert isinstance(result, BacktestResult)

    def test_equity_curve_not_empty(self, result):
        assert len(result.equity_curve) > 0

    def test_drawdown_series_not_empty(self, result):
        assert len(result.drawdown_series) > 0

    def test_metrics_populated(self, result):
        assert result.metrics.num_trades >= 0
        assert result.metrics.total_return_pct != 0.0 or result.metrics.num_trades == 0


class TestResultStructure:
    def test_equity_curve_dates_sorted(self, result):
        dates = [p.date for p in result.equity_curve]
        assert dates == sorted(dates)

    def test_drawdown_values_non_positive(self, result):
        for p in result.drawdown_series:
            assert p.value <= 0.0

    def test_equity_and_drawdown_same_length(self, result):
        assert len(result.equity_curve) == len(result.drawdown_series)

    def test_trades_dates_within_range(self, result, sma_config):
        for trade in result.trades:
            assert trade.entry_date >= sma_config.start_date
            assert trade.exit_date <= sma_config.end_date
            assert trade.entry_date <= trade.exit_date

    def test_trades_have_positive_prices(self, result):
        for trade in result.trades:
            assert trade.entry_price > 0
            assert trade.exit_price > 0


class TestMetricsSanity:
    def test_total_return_matches_equity_curve(self, result):
        first = result.equity_curve[0].value
        last = result.equity_curve[-1].value
        expected = (last - first) / first * 100
        assert result.metrics.total_return_pct == pytest.approx(expected, abs=0.1)

    def test_num_trades_matches_list(self, result):
        assert result.metrics.num_trades == len(result.trades)

    def test_win_rate_in_range(self, result):
        assert 0.0 <= result.metrics.win_rate_pct <= 100.0

    def test_max_drawdown_non_positive(self, result):
        assert result.metrics.max_drawdown_pct <= 0.0


class TestEdgeCases:
    def test_empty_universe_raises(self, engine):
        config = StrategyConfig(
            universe=["ZZZZZ_FAKE"],
            start_date=datetime.date(2015, 1, 1),
            end_date=datetime.date(2015, 12, 31),
            entry_rule="n/a",
            exit_rule="n/a",
            generated_code=SMA_CROSSOVER_CODE,
        )
        with pytest.raises(ValueError, match="No price data"):
            engine.run(config)
