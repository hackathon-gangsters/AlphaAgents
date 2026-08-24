"""Unit tests for backtest results payload builder — no real data needed."""

import datetime

from alpha_agents.backtest.models import (
    BacktestMetrics,
    BacktestResult,
    FillTiming,
    PositionSizing,
    Side,
    StrategyConfig,
    TimeSeriesPoint,
    Trade,
)
from alpha_agents.backtest.results import build_backtest_payload

EXPECTED_PAYLOAD_KEYS = {
    "metrics",
    "equityCurve",
    "drawdownSeries",
    "trades",
    "strategyConfig",
    "explanation",
}

EXPECTED_CONFIG_KEYS = {
    "universe",
    "startDate",
    "endDate",
    "entryRule",
    "exitRule",
    "positionSizing",
    "maxPositions",
    "fillTiming",
    "tradingFeePct",
}

EXPECTED_TRADE_KEYS = {
    "symbol",
    "side",
    "entryDate",
    "exitDate",
    "entryPrice",
    "exitPrice",
    "holdingDays",
    "pnlPct",
}


def _sample_result() -> BacktestResult:
    return BacktestResult(
        config=StrategyConfig(
            universe=["AAPL", "MSFT"],
            start_date=datetime.date(2020, 1, 1),
            end_date=datetime.date(2020, 12, 31),
            entry_rule="SMA(20) crosses above SMA(50)",
            exit_rule="SMA(20) crosses below SMA(50)",
            position_sizing=PositionSizing.EQUAL_WEIGHT,
            max_positions=5,
            fill_timing=FillTiming.NEXT_DAY_OPEN,
            trading_fee_pct=0.001,
            generated_code="def generate_signals(data): ...",
        ),
        equity_curve=[
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=100000.0),
            TimeSeriesPoint(date=datetime.date(2020, 6, 15), value=108000.0),
            TimeSeriesPoint(date=datetime.date(2020, 12, 31), value=112000.0),
        ],
        drawdown_series=[
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 6, 15), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 12, 31), value=-0.02),
        ],
        trades=[
            Trade(
                symbol="AAPL",
                side=Side.LONG,
                entry_date=datetime.date(2020, 3, 10),
                exit_date=datetime.date(2020, 5, 20),
                entry_price=100.0,
                exit_price=110.0,
                pnl_pct=9.8,
                holding_days=71,
            ),
            Trade(
                symbol="MSFT",
                side=Side.SHORT,
                entry_date=datetime.date(2020, 7, 1),
                exit_date=datetime.date(2020, 9, 15),
                entry_price=200.0,
                exit_price=190.0,
                pnl_pct=-5.1,
                holding_days=76,
            ),
        ],
        metrics=BacktestMetrics(
            total_return_pct=12.0,
            cagr_pct=12.0,
            max_drawdown_pct=-8.5,
            sharpe_ratio=1.32,
            sortino_ratio=1.85,
            calmar_ratio=1.41,
            win_rate_pct=50.0,
            profit_factor=1.92,
            num_trades=2,
            avg_holding_days=73.5,
        ),
    )


class TestPayloadStructure:
    def test_has_all_keys(self):
        payload = build_backtest_payload(_sample_result())
        assert set(payload.keys()) == EXPECTED_PAYLOAD_KEYS

    def test_metrics_formatted_as_label_value_strings(self):
        payload = build_backtest_payload(_sample_result())
        for metric in payload["metrics"]:
            assert isinstance(metric["label"], str)
            assert isinstance(metric["value"], str)
            assert len(metric["label"]) > 0

    def test_equity_curve_dates_as_iso_strings(self):
        payload = build_backtest_payload(_sample_result())
        for point in payload["equityCurve"]:
            assert isinstance(point["label"], str)
            assert isinstance(point["value"], int | float)
            datetime.date.fromisoformat(point["label"])

    def test_drawdown_series_same_shape(self):
        payload = build_backtest_payload(_sample_result())
        assert len(payload["drawdownSeries"]) == len(payload["equityCurve"])
        for point in payload["drawdownSeries"]:
            assert "label" in point and "value" in point

    def test_trades_camel_case_keys(self):
        payload = build_backtest_payload(_sample_result())
        for trade in payload["trades"]:
            assert set(trade.keys()) == EXPECTED_TRADE_KEYS

    def test_strategy_config_camel_case(self):
        payload = build_backtest_payload(_sample_result())
        assert set(payload["strategyConfig"].keys()) == EXPECTED_CONFIG_KEYS

    def test_explanation_is_string_list(self):
        payload = build_backtest_payload(_sample_result())
        explanation = payload["explanation"]
        assert isinstance(explanation, list)
        assert len(explanation) > 0
        assert all(isinstance(line, str) for line in explanation)
        joined = " ".join(explanation)
        assert "SMA(20)" in joined
        assert "12.0%" in joined
