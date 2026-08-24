"""Unit tests for report assembly helpers."""

import datetime

import pandas as pd

from alpha_agents.analysis.executors import run_core_analysis_pipeline
from alpha_agents.analysis.notebook import NotebookManager
from alpha_agents.analysis.report import (
    build_analysis_notebook_payload,
    populate_notebook_from_pipeline,
    resolve_chart_ref,
    resolve_table_ref,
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


def _pipeline_store() -> AnalysisStore:
    """Return a store seeded + pipeline run (4 artifacts ready)."""
    result = BacktestResult(
        config=StrategyConfig(
            universe=["AAPL", "MSFT"],
            start_date=datetime.date(2020, 1, 1),
            end_date=datetime.date(2020, 12, 31),
            entry_rule="SMA cross",
            exit_rule="SMA cross back",
        ),
        equity_curve=[
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=100_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 3, 15), value=95_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 6, 15), value=108_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 9, 15), value=105_000.0),
            TimeSeriesPoint(date=datetime.date(2020, 12, 31), value=115_000.0),
        ],
        drawdown_series=[
            TimeSeriesPoint(date=datetime.date(2020, 1, 2), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 3, 15), value=-0.05),
            TimeSeriesPoint(date=datetime.date(2020, 6, 15), value=0.0),
            TimeSeriesPoint(date=datetime.date(2020, 9, 15), value=-0.028),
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
                entry_date=datetime.date(2020, 5, 1),
                exit_date=datetime.date(2020, 7, 1),
                entry_price=150,
                exit_price=145,
                pnl_pct=-3.3,
                holding_days=61,
            ),
        ],
        metrics=BacktestMetrics(
            total_return_pct=15.0,
            cagr_pct=15.0,
            max_drawdown_pct=-5.0,
            sharpe_ratio=1.5,
            sortino_ratio=2.0,
            calmar_ratio=3.0,
            win_rate_pct=50.0,
            profit_factor=2.97,
            num_trades=2,
            avg_holding_days=60.5,
        ),
    )
    price_data = pd.DataFrame(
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
    store = AnalysisStore()
    store.seed_from_backtest(result, price_data)
    run_core_analysis_pipeline(store)
    return store


# ------------------------------------------------------------------
# build_analysis_notebook_payload
# ------------------------------------------------------------------


class TestBuildPayload:
    def test_payload_has_blocks_and_artifacts_index(self):
        store = _pipeline_store()
        nb = NotebookManager()
        populate_notebook_from_pipeline(store, nb)
        payload = build_analysis_notebook_payload(store, nb)
        assert "blocks" in payload
        assert "artifacts_index" in payload
        assert len(payload["blocks"]) > 0
        assert len(payload["artifacts_index"]) == 4

    def test_narrative_appended_as_synthesis_block(self):
        store = _pipeline_store()
        nb = NotebookManager()
        payload = build_analysis_notebook_payload(
            store, nb, narrative="Strategy looks solid."
        )
        blocks = payload["blocks"]
        last = blocks[-1]
        assert last["title"] == "Synthesis"
        assert last["content"]["body"] == "Strategy looks solid."

    def test_no_narrative_no_synthesis_block(self):
        store = _pipeline_store()
        nb = NotebookManager()
        nb.add_text("Some block", "content")
        payload = build_analysis_notebook_payload(store, nb, narrative=None)
        titles = [b["title"] for b in payload["blocks"]]
        assert "Synthesis" not in titles

    def test_artifacts_index_matches_store(self):
        store = _pipeline_store()
        nb = NotebookManager()
        payload = build_analysis_notebook_payload(store, nb)
        idx = payload["artifacts_index"]
        task_types = [e["task_type"] for e in idx]
        assert "performance_attribution" in task_types
        assert "drawdown_analysis" in task_types
        assert "transaction_cost_sensitivity" in task_types
        assert "robustness" in task_types


# ------------------------------------------------------------------
# populate_notebook_from_pipeline
# ------------------------------------------------------------------


class TestPopulateFromPipeline:
    def test_populates_blocks_from_four_artifacts(self):
        store = _pipeline_store()
        nb = NotebookManager()
        populate_notebook_from_pipeline(store, nb)
        assert len(nb) > 0

    def test_text_blocks_contain_summary_bullets(self):
        store = _pipeline_store()
        nb = NotebookManager()
        populate_notebook_from_pipeline(store, nb)
        text_blocks = [b for b in nb.blocks if b.kind == "text"]
        assert len(text_blocks) >= 4
        for tb in text_blocks:
            assert "- " in tb.content["body"]


# ------------------------------------------------------------------
# resolve refs
# ------------------------------------------------------------------


class TestResolveRefs:
    def test_resolve_chart_ref_returns_spec(self):
        store = _pipeline_store()
        result = resolve_chart_ref(store, "pnl_waterfall")
        assert result is not None
        assert result["ref_id"] == "pnl_waterfall"
        assert result["kind"] == "chart"
        assert result["chartType"] == "waterfall"
        assert isinstance(result["payload"], list)

    def test_resolve_chart_ref_missing_returns_none(self):
        store = AnalysisStore()
        assert resolve_chart_ref(store, "nonexistent") is None

    def test_resolve_table_ref_returns_data(self):
        store = _pipeline_store()
        result = resolve_table_ref(store, "trades")
        assert result is not None
        assert result["ref_id"] == "trades"
        assert result["kind"] == "table"
        assert "columns" in result["payload"]
        assert "rows" in result["payload"]

    def test_resolve_table_ref_missing_returns_none(self):
        store = AnalysisStore()
        assert resolve_table_ref(store, "nonexistent") is None

    def test_resolve_table_ref_respects_max_rows(self):
        store = AnalysisStore()
        store.put_table("big", pd.DataFrame({"x": range(100)}))
        result = resolve_table_ref(store, "big", max_rows=5)
        assert result is not None
        assert len(result["payload"]["rows"]) == 5
