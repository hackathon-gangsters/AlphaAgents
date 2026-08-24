"""Integration tests for backtest LangChain tools — uses real parquet data."""

import json

import pytest

from alpha_agents.tools.backtest_tools import plan_strategy, run_backtest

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


class TestPlanStrategyValidation:
    def test_requires_symbols_or_filter(self):
        with pytest.raises(Exception, match="Provide either"):
            plan_strategy.invoke(
                {
                    "entry_rule": "test",
                    "exit_rule": "test",
                    "start_date": "2015-01-01",
                    "end_date": "2015-12-31",
                }
            )

    def test_rejects_empty_universe(self):
        with pytest.raises(Exception, match="No symbols matched"):
            plan_strategy.invoke(
                {
                    "entry_rule": "test",
                    "exit_rule": "test",
                    "start_date": "2015-01-01",
                    "end_date": "2015-12-31",
                    "industry": "ZZZZZ_NONEXISTENT",
                }
            )


class TestRunBacktest:
    def test_returns_full_payload(self):
        result = json.loads(
            run_backtest.invoke(
                {
                    "entry_rule": "SMA(20) crosses above SMA(50)",
                    "exit_rule": "SMA(20) crosses below SMA(50)",
                    "generated_code": SMA_CROSSOVER_CODE,
                    "start_date": "2015-01-01",
                    "end_date": "2015-12-31",
                    "symbols": ["AAPL", "MSFT"],
                    "max_positions": 2,
                }
            )
        )
        assert set(result.keys()) == {
            "metrics",
            "equityCurve",
            "drawdownSeries",
            "trades",
            "strategyConfig",
            "explanation",
        }
        assert len(result["equityCurve"]) > 0
        assert len(result["metrics"]) == 10
        assert isinstance(result["trades"], list)

    def test_fake_symbol_raises(self):
        with pytest.raises(Exception, match="No price data"):
            run_backtest.invoke(
                {
                    "entry_rule": "test",
                    "exit_rule": "test",
                    "generated_code": SMA_CROSSOVER_CODE,
                    "start_date": "2015-01-01",
                    "end_date": "2015-12-31",
                    "symbols": ["ZZZZZ_FAKE"],
                }
            )
