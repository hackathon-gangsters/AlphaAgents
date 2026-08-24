"""Unit tests for AnalysisStore — no real data or LLM calls needed."""

import datetime

import pandas as pd

from alpha_agents.analysis.models import (
    AnalysisArtifact,
    ArtifactSummary,
    Claim,
    ClaimSupport,
)
from alpha_agents.analysis.store import SCHEMA_PREVIEW_ROWS, AnalysisStore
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
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=100_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 6, 15), value=108_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 12, 31), value=112_000.0),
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
                "volume": 1_000_000.0,
            },
            {
                "date": "2020-01-02",
                "symbol": "MSFT",
                "open": 157.0,
                "high": 158.0,
                "low": 156.0,
                "close": 157.5,
                "adj_close": 157.5,
                "volume": 2_000_000.0,
            },
        ]
    )


def _sample_artifact(artifact_id: str = "a_001") -> AnalysisArtifact:
    return AnalysisArtifact(
        artifact_id=artifact_id,
        task_type="performance_attribution",
        title="Performance Attribution Summary",
        question="Where did returns come from?",
        summary=ArtifactSummary(
            summary_bullets=[
                "Top 5 symbols contributed 63% of total PnL.",
                "Beta exposure was 0.82 over the period.",
            ],
            claims=[
                Claim(
                    text="Top 5 symbols contributed 63% of total PnL.",
                    support=[
                        ClaimSupport(
                            kind="scalar",
                            label="top5_contribution_pct",
                            value=63.0,
                        )
                    ],
                    refs=["ref_tbl_001"],
                ),
            ],
        ),
    )


# ------------------------------------------------------------------
# Tables
# ------------------------------------------------------------------


class TestTableOperations:
    def test_put_and_get_roundtrip(self):
        store = AnalysisStore()
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
        ref = store.put_table("my_table", df)
        assert ref == "my_table"
        retrieved = store.get_table("my_table")
        assert retrieved is not None
        pd.testing.assert_frame_equal(retrieved, df)

    def test_get_nonexistent_returns_none(self):
        store = AnalysisStore()
        assert store.get_table("no_such_table") is None

    def test_list_tables_empty_and_populated(self):
        store = AnalysisStore()
        assert store.list_tables() == []
        store.put_table("t1", pd.DataFrame({"x": [1]}))
        store.put_table("t2", pd.DataFrame({"y": [2]}))
        assert set(store.list_tables()) == {"t1", "t2"}


# ------------------------------------------------------------------
# Charts
# ------------------------------------------------------------------


class TestChartOperations:
    def test_put_and_get_roundtrip(self):
        store = AnalysisStore()
        spec = {"chartType": "line", "title": "Equity", "data": [{"x": 1, "y": 2}]}
        ref = store.put_chart("eq_chart", spec)
        assert ref == "eq_chart"
        assert store.get_chart("eq_chart") == spec

    def test_get_nonexistent_returns_none(self):
        store = AnalysisStore()
        assert store.get_chart("missing") is None

    def test_list_charts(self):
        store = AnalysisStore()
        store.put_chart("c1", {"chartType": "bar"})
        store.put_chart("c2", {"chartType": "line"})
        assert set(store.list_charts()) == {"c1", "c2"}


# ------------------------------------------------------------------
# Metrics
# ------------------------------------------------------------------


class TestMetricOperations:
    def test_put_and_get_roundtrip(self):
        store = AnalysisStore()
        store.put_metric("sharpe", 1.32)
        assert store.get_metric("sharpe") == 1.32

    def test_get_nonexistent_returns_none(self):
        store = AnalysisStore()
        assert store.get_metric("missing") is None

    def test_list_metrics_returns_dict(self):
        store = AnalysisStore()
        store.put_metric("sharpe", 1.32)
        store.put_metric("cagr", 12.0)
        metrics = store.list_metrics()
        assert isinstance(metrics, dict)
        assert metrics == {"sharpe": 1.32, "cagr": 12.0}


# ------------------------------------------------------------------
# Artifacts
# ------------------------------------------------------------------


class TestArtifactOperations:
    def test_next_artifact_id_increments(self):
        store = AnalysisStore()
        assert store.next_artifact_id() == "a_001"
        assert store.next_artifact_id() == "a_002"
        assert store.next_artifact_id() == "a_003"

    def test_put_and_get_roundtrip(self):
        store = AnalysisStore()
        artifact = _sample_artifact("a_010")
        store.put_artifact(artifact)
        retrieved = store.get_artifact("a_010")
        assert retrieved is not None
        assert retrieved.artifact_id == "a_010"
        assert retrieved.task_type == "performance_attribution"

    def test_get_nonexistent_returns_none(self):
        store = AnalysisStore()
        assert store.get_artifact("a_999") is None

    def test_list_artifacts(self):
        store = AnalysisStore()
        store.put_artifact(_sample_artifact("a_001"))
        store.put_artifact(_sample_artifact("a_002"))
        assert set(store.list_artifacts()) == {"a_001", "a_002"}

    def test_get_all_artifact_summaries_shape(self):
        store = AnalysisStore()
        store.put_artifact(_sample_artifact("a_001"))
        summaries = store.get_all_artifact_summaries()
        assert "a_001" in summaries
        s = summaries["a_001"]
        assert set(s.keys()) == {
            "artifact_id",
            "task_type",
            "title",
            "question",
            "summary_bullets",
            "claims",
            "refs",
            "plausibility_flags",
            "assumptions",
            "limitations",
        }

    def test_summaries_do_not_leak_outputs(self):
        store = AnalysisStore()
        store.put_artifact(_sample_artifact("a_001"))
        summaries = store.get_all_artifact_summaries()
        assert "outputs" not in summaries["a_001"]


# ------------------------------------------------------------------
# Schema
# ------------------------------------------------------------------


class TestSchema:
    def test_schema_empty_store(self):
        store = AnalysisStore()
        s = store.schema()
        assert s == {
            "tables": {},
            "metrics": {},
            "charts": {},
            "artifacts": [],
        }

    def test_schema_after_seeding(self):
        store = AnalysisStore()
        store.seed_from_backtest(_sample_result(), _sample_price_data())
        s = store.schema()
        assert set(s["tables"].keys()) == {
            "equity_curve",
            "drawdown_series",
            "trades",
            "price_data",
        }
        assert len(s["metrics"]) == 10
        assert s["charts"] == {}
        assert s["artifacts"] == []

    def test_schema_table_has_columns_rows_head(self):
        store = AnalysisStore()
        df = pd.DataFrame({"x": range(20), "y": range(20)})
        store.put_table("big", df)
        tbl = store.schema()["tables"]["big"]
        assert "columns" in tbl
        assert tbl["rows"] == 20
        assert len(tbl["head"]) == SCHEMA_PREVIEW_ROWS

    def test_schema_chart_entry(self):
        store = AnalysisStore()
        store.put_chart(
            "my_chart",
            {"chartType": "bar", "title": "PnL", "data": [{"x": 1}, {"x": 2}]},
        )
        ch = store.schema()["charts"]["my_chart"]
        assert ch["chartType"] == "bar"
        assert ch["title"] == "PnL"
        assert ch["data_points"] == 2


# ------------------------------------------------------------------
# seed_from_backtest
# ------------------------------------------------------------------


class TestSeedFromBacktest:
    def test_seeds_four_tables(self):
        store = AnalysisStore()
        store.seed_from_backtest(_sample_result(), _sample_price_data())
        assert set(store.list_tables()) == {
            "equity_curve",
            "drawdown_series",
            "trades",
            "price_data",
        }

    def test_seeds_all_metric_fields(self):
        store = AnalysisStore()
        store.seed_from_backtest(_sample_result(), _sample_price_data())
        expected_fields = {
            "total_return_pct",
            "cagr_pct",
            "max_drawdown_pct",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "win_rate_pct",
            "profit_factor",
            "num_trades",
            "avg_holding_days",
        }
        assert set(store.list_metrics().keys()) == expected_fields

    def test_equity_curve_shape(self):
        store = AnalysisStore()
        store.seed_from_backtest(_sample_result(), _sample_price_data())
        df = store.get_table("equity_curve")
        assert df is not None
        assert list(df.columns) == ["date", "value"]
        assert len(df) == 3

    def test_trades_table_columns(self):
        store = AnalysisStore()
        store.seed_from_backtest(_sample_result(), _sample_price_data())
        df = store.get_table("trades")
        assert df is not None
        expected_cols = {
            "symbol",
            "side",
            "entry_date",
            "exit_date",
            "entry_price",
            "exit_price",
            "pnl_pct",
            "holding_days",
        }
        assert set(df.columns) == expected_cols
