"""Unit tests for the 4 deterministic analysis executors + pipeline."""

import datetime
from unittest.mock import patch

import pandas as pd

from alpha_agents.analysis.executors import (
    run_core_analysis_pipeline,
    run_drawdown_analysis,
    run_performance_attribution,
    run_robustness_check,
    run_transaction_cost_sensitivity,
)
from alpha_agents.analysis.store import AnalysisStore
from alpha_agents.backtest.models import (
    BacktestMetrics,
    BacktestResult,
    Side,
    StrategyConfig,
    TimeSeriesPoint,
    Trade,
)


def _sample_result() -> BacktestResult:
    """Rich backtest result with multiple symbols, drawdowns, and trades."""
    return BacktestResult(
        config=StrategyConfig(
            universe=["AAPL", "MSFT", "GOOG"],
            start_date=datetime.date(2020, 1, 1),
            end_date=datetime.date(2020, 12, 31),
            entry_rule="SMA cross",
            exit_rule="SMA cross back",
        ),
        equity_curve=[
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=100_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 2, 15), value=102_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 3, 15), value=95_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 5, 1), value=103_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 6, 15), value=108_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 8, 1), value=104_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 9, 15), value=110_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 11, 1), value=113_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 12, 31), value=115_000.0),
        ],
        drawdown_series=[
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 2, 15), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 3, 15), value=-0.069),
            TimeSeriesPoint(date=datetime.date(2020, 5, 1), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 6, 15), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 8, 1), value=-0.037),
            TimeSeriesPoint(date=datetime.date(2020, 9, 15), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 11, 1), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 12, 31), value=0.0),
        ],
        trades=[
            Trade(
                symbol="AAPL",
                side=Side.LONG,
                entry_date=datetime.date(2020, 2, 1),
                exit_date=datetime.date(2020, 4, 1),
                entry_price=100,
                exit_price=110,
                pnl_pct=9.8,
                holding_days=60,
            ),
            Trade(
                symbol="MSFT",
                side=Side.LONG,
                entry_date=datetime.date(2020, 3, 1),
                exit_date=datetime.date(2020, 5, 1),
                entry_price=150,
                exit_price=145,
                pnl_pct=-3.3,
                holding_days=61,
            ),
            Trade(
                symbol="GOOG",
                side=Side.LONG,
                entry_date=datetime.date(2020, 6, 1),
                exit_date=datetime.date(2020, 8, 1),
                entry_price=1400,
                exit_price=1500,
                pnl_pct=7.1,
                holding_days=61,
            ),
            Trade(
                symbol="AAPL",
                side=Side.LONG,
                entry_date=datetime.date(2020, 9, 1),
                exit_date=datetime.date(2020, 11, 1),
                entry_price=120,
                exit_price=125,
                pnl_pct=4.2,
                holding_days=61,
            ),
        ],
        metrics=BacktestMetrics(
            total_return_pct=15.0,
            cagr_pct=15.0,
            max_drawdown_pct=-6.9,
            sharpe_ratio=1.5,
            sortino_ratio=2.0,
            calmar_ratio=2.17,
            win_rate_pct=75.0,
            profit_factor=3.2,
            num_trades=4,
            avg_holding_days=60.75,
        ),
    )


def _sample_price_data() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "date": "2020-01-02",
                "symbol": "AAPL",
                "open": 74.0,
                "high": 75.0,
                "low": 73.0,
                "close": 74.5,
                "adj_close": 74.5,
                "volume": 1e6,
            },
        ]
    )


def _seeded_store() -> AnalysisStore:
    store = AnalysisStore()
    store.seed_from_backtest(_sample_result(), _sample_price_data())
    return store


# ------------------------------------------------------------------
# Performance Attribution
# ------------------------------------------------------------------


class TestPerformanceAttribution:
    def test_produces_artifact_with_correct_type(self):
        store = _seeded_store()
        artifact = run_performance_attribution(store)
        assert artifact.task_type == "performance_attribution"
        assert artifact.artifact_id.startswith("a_")
        assert artifact.title == "Performance Attribution"

    def test_pnl_by_symbol_table_created(self):
        store = _seeded_store()
        run_performance_attribution(store)
        df = store.get_table("pnl_by_symbol")
        assert df is not None
        assert "symbol" in df.columns
        assert "total_pnl_pct" in df.columns

    def test_top_contribution_metric(self):
        store = _seeded_store()
        run_performance_attribution(store)
        val = store.get_metric("top5_contribution_pct")
        assert val is not None
        assert 0 <= val <= 100

    def test_pnl_waterfall_chart_created(self):
        store = _seeded_store()
        run_performance_attribution(store)
        chart = store.get_chart("pnl_waterfall")
        assert chart is not None
        assert chart["chartType"] == "waterfall"

    def test_summary_has_bullets_and_claims(self):
        store = _seeded_store()
        artifact = run_performance_attribution(store)
        assert len(artifact.summary.summary_bullets) >= 2
        assert len(artifact.summary.claims) >= 1
        assert len(artifact.summary.claims[0].refs) >= 1

    def test_empty_trades_returns_empty_artifact(self):
        store = AnalysisStore()
        store.put_table("trades", pd.DataFrame())
        store.put_table(
            "equity_curve", pd.DataFrame({"date": ["2020-01-02"], "value": [100000]})
        )
        artifact = run_performance_attribution(store)
        assert "Insufficient data" in artifact.summary.summary_bullets[0]


# ------------------------------------------------------------------
# Drawdown Analysis
# ------------------------------------------------------------------


class TestDrawdownAnalysis:
    def test_produces_artifact_with_correct_type(self):
        store = _seeded_store()
        artifact = run_drawdown_analysis(store)
        assert artifact.task_type == "drawdown_analysis"

    def test_drawdown_events_table_created(self):
        store = _seeded_store()
        run_drawdown_analysis(store)
        df = store.get_table("drawdown_events")
        assert df is not None
        expected_cols = {
            "episode",
            "start",
            "trough_date",
            "end",
            "max_dd_pct",
            "duration_days",
        }
        assert expected_cols == set(df.columns)

    def test_underwater_chart_created(self):
        store = _seeded_store()
        run_drawdown_analysis(store)
        chart = store.get_chart("underwater_chart")
        assert chart is not None
        assert chart["chartType"] == "area"

    def test_metrics_stored(self):
        store = _seeded_store()
        run_drawdown_analysis(store)
        assert store.get_metric("max_drawdown_duration_days") is not None
        assert store.get_metric("num_drawdown_episodes") is not None
        assert store.get_metric("num_drawdown_episodes") >= 1

    def test_no_drawdown_episodes(self):
        store = AnalysisStore()
        store.put_table(
            "equity_curve",
            pd.DataFrame(
                {
                    "date": ["2020-01-02", "2020-06-15", "2020-12-31"],
                    "value": [100000, 105000, 110000],
                }
            ),
        )
        store.put_table(
            "drawdown_series",
            pd.DataFrame(
                {
                    "date": ["2020-01-02", "2020-06-15", "2020-12-31"],
                    "value": [0.0, 0.0, 0.0],
                }
            ),
        )
        artifact = run_drawdown_analysis(store)
        assert "No drawdown episodes" in artifact.summary.summary_bullets[0]


# ------------------------------------------------------------------
# Transaction Cost Sensitivity
# ------------------------------------------------------------------


class TestTransactionCostSensitivity:
    def test_produces_artifact_with_correct_type(self):
        store = _seeded_store()
        artifact = run_transaction_cost_sensitivity(store)
        assert artifact.task_type == "transaction_cost_sensitivity"

    def test_cost_sensitivity_table_has_expected_rows(self):
        store = _seeded_store()
        run_transaction_cost_sensitivity(store)
        df = store.get_table("cost_sensitivity")
        assert df is not None
        assert len(df) == 6
        assert "cost_bps" in df.columns
        assert "net_return_pct" in df.columns

    def test_cost_sensitivity_chart_created(self):
        store = _seeded_store()
        run_transaction_cost_sensitivity(store)
        chart = store.get_chart("cost_sensitivity_chart")
        assert chart is not None
        assert chart["chartType"] == "line"

    def test_breakeven_metric_stored(self):
        store = _seeded_store()
        run_transaction_cost_sensitivity(store)
        assert store.get_metric("breakeven_cost_bps") is not None

    def test_turnover_metric_stored(self):
        store = _seeded_store()
        run_transaction_cost_sensitivity(store)
        val = store.get_metric("annualized_turnover")
        assert val is not None
        assert val > 0

    def test_zero_cost_return_matches_gross(self):
        store = _seeded_store()
        run_transaction_cost_sensitivity(store)
        df = store.get_table("cost_sensitivity")
        assert df is not None
        zero_row = df[df["cost_bps"] == 0].iloc[0]
        trades = store.get_table("trades")
        assert trades is not None
        gross = round(float(trades["pnl_pct"].sum()), 2)
        assert zero_row["net_return_pct"] == gross


# ------------------------------------------------------------------
# Robustness Check
# ------------------------------------------------------------------


class TestRobustnessCheck:
    def test_produces_artifact_with_correct_type(self):
        store = _seeded_store()
        artifact = run_robustness_check(store)
        assert artifact.task_type == "robustness"

    def test_subperiod_metrics_table_created(self):
        store = _seeded_store()
        run_robustness_check(store)
        df = store.get_table("subperiod_metrics")
        assert df is not None
        assert "period" in df.columns
        assert "total_return_pct" in df.columns
        assert "sharpe_ratio" in df.columns

    def test_sharpe_cv_metric_stored(self):
        store = _seeded_store()
        run_robustness_check(store)
        val = store.get_metric("sharpe_cv")
        assert val is not None
        assert val >= 0

    def test_rolling_sharpe_chart_created(self):
        store = _seeded_store()
        run_robustness_check(store)
        chart = store.get_chart("rolling_sharpe_chart")
        assert chart is not None
        assert chart["chartType"] == "line"


# ------------------------------------------------------------------
# Core Pipeline
# ------------------------------------------------------------------


class TestCorePipeline:
    def test_pipeline_produces_four_artifacts(self):
        store = _seeded_store()
        run_core_analysis_pipeline(store)
        assert len(store.list_artifacts()) == 4

    def test_artifact_ids_are_sequential(self):
        store = _seeded_store()
        run_core_analysis_pipeline(store)
        ids = store.list_artifacts()
        assert ids == ["a_001", "a_002", "a_003", "a_004"]

    def test_artifact_task_types(self):
        store = _seeded_store()
        run_core_analysis_pipeline(store)
        types = [store.get_artifact(aid).task_type for aid in store.list_artifacts()]
        assert types == [
            "performance_attribution",
            "drawdown_analysis",
            "transaction_cost_sensitivity",
            "robustness",
        ]

    def test_pipeline_survives_individual_failure(self):
        store = _seeded_store()
        with patch(
            "alpha_agents.analysis.executors.run_drawdown_analysis",
            side_effect=RuntimeError("boom"),
        ):
            run_core_analysis_pipeline(store)
        artifacts = store.list_artifacts()
        assert len(artifacts) == 3
        types = [store.get_artifact(aid).task_type for aid in artifacts]
        assert "drawdown_analysis" not in types
        assert "performance_attribution" in types
        assert "robustness" in types
