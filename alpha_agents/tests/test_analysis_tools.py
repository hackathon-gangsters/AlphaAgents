"""Unit tests for the analysis tools (get_schema, execute_python_code, plot)."""

import datetime
import json

import pandas as pd

from alpha_agents.analysis.store import AnalysisStore
from alpha_agents.backtest.models import (
    BacktestMetrics,
    BacktestResult,
    Side,
    StrategyConfig,
    TimeSeriesPoint,
    Trade,
)
from alpha_agents.tools.analysis_tools import build_analysis_tools


def _seeded_store() -> AnalysisStore:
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
                side=Side.LONG,
                entry_date=datetime.date(2020, 4, 1),
                exit_date=datetime.date(2020, 8, 1),
                entry_price=150.0,
                exit_price=160.0,
                pnl_pct=6.5,
                holding_days=122,
            ),
        ],
        metrics=BacktestMetrics(
            total_return_pct=12.0,
            cagr_pct=12.0,
            max_drawdown_pct=-8.5,
            sharpe_ratio=1.32,
            sortino_ratio=1.85,
            calmar_ratio=1.41,
            win_rate_pct=100.0,
            profit_factor=999.0,
            num_trades=2,
            avg_holding_days=96.5,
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
    return store


def _tool_map(store: AnalysisStore) -> dict:
    return {t.name: t for t in build_analysis_tools(store)}


# ------------------------------------------------------------------
# get_schema
# ------------------------------------------------------------------


class TestGetSchema:
    def test_returns_valid_json(self):
        tools = _tool_map(_seeded_store())
        raw = tools["get_schema"].invoke({})
        parsed = json.loads(raw)
        assert "tables" in parsed
        assert "metrics" in parsed
        assert "charts" in parsed

    def test_tables_present_after_seed(self):
        tools = _tool_map(_seeded_store())
        schema = json.loads(tools["get_schema"].invoke({}))
        assert set(schema["tables"].keys()) == {
            "equity_curve",
            "drawdown_series",
            "trades",
            "price_data",
        }

    def test_metrics_present_after_seed(self):
        tools = _tool_map(_seeded_store())
        schema = json.loads(tools["get_schema"].invoke({}))
        assert schema["metrics"]["sharpe_ratio"] == 1.32

    def test_empty_store(self):
        tools = _tool_map(AnalysisStore())
        schema = json.loads(tools["get_schema"].invoke({}))
        assert schema["tables"] == {}
        assert schema["metrics"] == {}


# ------------------------------------------------------------------
# execute_python_code
# ------------------------------------------------------------------


class TestExecutePythonCode:
    def test_dataframe_result_stored(self):
        store = _seeded_store()
        tools = _tool_map(store)
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": 'result = trades[["symbol", "pnl_pct"]]',
                    "input_refs": ["trades"],
                    "output_name": "pnl_subset",
                }
            )
        )
        assert result["kind"] == "table"
        assert result["output_name"] == "pnl_subset"
        assert result["rows"] == 2
        assert "symbol" in result["columns"]
        assert store.get_table("pnl_subset") is not None

    def test_scalar_result_stored_as_metric(self):
        store = _seeded_store()
        tools = _tool_map(store)
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": "result = float(trades['pnl_pct'].mean())",
                    "input_refs": ["trades"],
                    "output_name": "avg_pnl",
                }
            )
        )
        assert result["kind"] == "metric"
        assert result["output_name"] == "avg_pnl"
        assert store.get_metric("avg_pnl") is not None

    def test_dict_result_stored_as_metrics(self):
        store = _seeded_store()
        tools = _tool_map(store)
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": 'result = {"total": float(trades["pnl_pct"].sum()), "count": len(trades)}',
                    "input_refs": ["trades"],
                }
            )
        )
        assert result["kind"] == "metrics"
        assert store.get_metric("total") is not None
        assert store.get_metric("count") is not None

    def test_series_result_stored_as_table(self):
        store = _seeded_store()
        tools = _tool_map(store)
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": "result = trades.groupby('symbol')['pnl_pct'].sum()",
                    "input_refs": ["trades"],
                    "output_name": "pnl_by_symbol",
                }
            )
        )
        assert result["kind"] == "table"
        assert store.get_table("pnl_by_symbol") is not None

    def test_auto_generates_output_name(self):
        store = _seeded_store()
        tools = _tool_map(store)
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": 'result = trades[["symbol"]]',
                    "input_refs": ["trades"],
                }
            )
        )
        assert result["kind"] == "table"
        assert result["output_name"].startswith("computed_")

    def test_missing_result_variable(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": "x = 42",
                    "input_refs": ["trades"],
                }
            )
        )
        assert "error" in result
        assert "result" in result["error"].lower()

    def test_missing_input_ref(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": "result = no_such_table.head()",
                    "input_refs": ["no_such_table"],
                }
            )
        )
        assert "error" in result
        assert "not found" in result["error"]

    def test_syntax_error_rejected(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": "def broken(:\n  result = 1",
                    "input_refs": ["trades"],
                }
            )
        )
        assert "error" in result
        assert "violations" in result

    def test_import_rejected(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": "import os\nresult = os.listdir('.')",
                    "input_refs": ["trades"],
                }
            )
        )
        assert "error" in result
        assert any("import" in v.lower() for v in result["violations"])

    def test_forbidden_call_rejected(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": "result = eval('1+1')",
                    "input_refs": ["trades"],
                }
            )
        )
        assert "error" in result

    def test_runtime_error_caught(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["execute_python_code"].invoke(
                {
                    "code": "result = 1 / 0",
                    "input_refs": ["trades"],
                }
            )
        )
        assert result["error"] == "Execution failed"
        assert result["error_type"] == "ZeroDivisionError"


# ------------------------------------------------------------------
# plot
# ------------------------------------------------------------------


class TestPlot:
    def test_creates_chart_in_store(self):
        store = _seeded_store()
        tools = _tool_map(store)
        result = json.loads(
            tools["plot"].invoke(
                {
                    "data_ref": "equity_curve",
                    "chart_type": "line",
                    "x_key": "date",
                    "y_key": "value",
                    "title": "Equity Curve",
                }
            )
        )
        assert result["chartType"] == "line"
        assert result["data_points"] == 3
        chart_ref = result["chart_ref"]
        assert store.get_chart(chart_ref) is not None

    def test_custom_chart_name(self):
        store = _seeded_store()
        tools = _tool_map(store)
        result = json.loads(
            tools["plot"].invoke(
                {
                    "data_ref": "equity_curve",
                    "chart_type": "area",
                    "x_key": "date",
                    "y_key": "value",
                    "title": "Equity",
                    "chart_name": "my_equity_chart",
                }
            )
        )
        assert result["chart_ref"] == "my_equity_chart"
        assert store.get_chart("my_equity_chart") is not None

    def test_chart_spec_structure(self):
        store = _seeded_store()
        tools = _tool_map(store)
        tools["plot"].invoke(
            {
                "data_ref": "equity_curve",
                "chart_type": "bar",
                "x_key": "date",
                "y_key": "value",
                "title": "Test",
                "chart_name": "spec_test",
            }
        )
        spec = store.get_chart("spec_test")
        assert spec is not None
        assert spec["chartType"] == "bar"
        assert spec["xKey"] == "date"
        assert spec["yKey"] == "value"
        assert len(spec["data"]) == 3
        assert "date" in spec["data"][0]
        assert "value" in spec["data"][0]

    def test_invalid_chart_type(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["plot"].invoke(
                {
                    "data_ref": "equity_curve",
                    "chart_type": "pie",
                    "x_key": "date",
                    "y_key": "value",
                    "title": "Bad",
                }
            )
        )
        assert "error" in result
        assert "valid" in result

    def test_missing_table(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["plot"].invoke(
                {
                    "data_ref": "nonexistent",
                    "chart_type": "line",
                    "x_key": "date",
                    "y_key": "value",
                    "title": "Bad",
                }
            )
        )
        assert "error" in result
        assert "not found" in result["error"]

    def test_missing_column(self):
        tools = _tool_map(_seeded_store())
        result = json.loads(
            tools["plot"].invoke(
                {
                    "data_ref": "equity_curve",
                    "chart_type": "line",
                    "x_key": "nonexistent_col",
                    "y_key": "value",
                    "title": "Bad",
                }
            )
        )
        assert "error" in result
        assert "nonexistent_col" in result["error"]
