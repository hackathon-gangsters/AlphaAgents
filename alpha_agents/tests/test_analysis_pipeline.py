"""Unit tests for the analysis pipeline orchestrator."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from alpha_agents.analysis.notebook import NotebookManager
from alpha_agents.analysis.pipeline import (
    AnalysisPipelineOrchestrator,
    _build_tool_schemas,
    _invoke_tool,
    _record_tool_block,
)
from alpha_agents.analysis.store import AnalysisStore
from alpha_agents.api.schemas import StreamEventType
from alpha_agents.tools.analysis_tools import _capture_result, build_analysis_tools

# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _make_store() -> AnalysisStore:
    store = AnalysisStore()
    store.put_table("trades", pd.DataFrame({"symbol": ["AAPL"], "pnl_pct": [9.8]}))
    store.put_metric("sharpe_ratio", 1.32)
    return store


# ------------------------------------------------------------------
# _invoke_tool
# ------------------------------------------------------------------


class TestInvokeTool:
    def test_success(self):
        tool = MagicMock()
        tool.invoke.return_value = '{"ok": true}'
        result = _invoke_tool({"my_tool": tool}, "my_tool", {"x": 1})
        assert json.loads(result) == {"ok": True}
        tool.invoke.assert_called_once_with({"x": 1})

    def test_unknown_tool(self):
        result = _invoke_tool({}, "missing_tool", {})
        parsed = json.loads(result)
        assert "error" in parsed
        assert "Unknown tool" in parsed["error"]

    def test_exception_caught(self):
        tool = MagicMock()
        tool.invoke.side_effect = ValueError("bad args")
        result = _invoke_tool({"bad_tool": tool}, "bad_tool", {})
        parsed = json.loads(result)
        assert "error" in parsed
        assert "ValueError" in parsed["error"]
        assert "hint" in parsed


# ------------------------------------------------------------------
# _record_tool_block
# ------------------------------------------------------------------


class TestRecordToolBlock:
    def test_table_block(self):
        nb = NotebookManager()
        store = AnalysisStore()
        _record_tool_block(
            nb,
            store,
            "execute_python_code",
            json.dumps(
                {
                    "kind": "table",
                    "output_name": "test_table",
                    "columns": ["a", "b"],
                    "head": [{"a": 1, "b": 2}],
                }
            ),
        )
        assert len(nb) == 1
        assert nb.blocks[0].kind == "table"

    def test_metric_block(self):
        nb = NotebookManager()
        store = AnalysisStore()
        _record_tool_block(
            nb,
            store,
            "execute_python_code",
            json.dumps(
                {
                    "kind": "metric",
                    "output_name": "test_metric",
                    "value": 42.0,
                }
            ),
        )
        assert len(nb) == 1
        assert nb.blocks[0].kind == "metric"

    def test_metrics_block(self):
        nb = NotebookManager()
        store = AnalysisStore()
        _record_tool_block(
            nb,
            store,
            "execute_python_code",
            json.dumps(
                {
                    "kind": "metrics",
                    "values": {"a": 1, "b": 2},
                }
            ),
        )
        assert len(nb) == 2

    def test_plot_block(self):
        nb = NotebookManager()
        store = AnalysisStore()
        store.put_chart(
            "test_chart", {"chartType": "line", "data": [{"label": "x", "value": 1}]}
        )
        _record_tool_block(
            nb,
            store,
            "plot",
            json.dumps(
                {
                    "chart_ref": "test_chart",
                    "chartType": "line",
                    "title": "Test",
                }
            ),
        )
        assert len(nb) == 1
        assert nb.blocks[0].kind == "chart"

    def test_error_ignored(self):
        nb = NotebookManager()
        store = AnalysisStore()
        _record_tool_block(
            nb, store, "execute_python_code", json.dumps({"error": "oops"})
        )
        assert len(nb) == 0

    def test_invalid_json_ignored(self):
        nb = NotebookManager()
        store = AnalysisStore()
        _record_tool_block(nb, store, "execute_python_code", "not json")
        assert len(nb) == 0


# ------------------------------------------------------------------
# _capture_result
# ------------------------------------------------------------------


class TestCaptureResult:
    def test_dict_of_lists_stored_as_table(self):
        store = AnalysisStore()
        result = {"month": ["Jan", "Feb", "Mar"], "returns": [0.05, -0.02, 0.08]}
        summary = json.loads(_capture_result(store, result, None))
        assert summary["kind"] == "table"
        assert summary["columns"] == ["month", "returns"]
        assert summary["rows"] == 3
        df = store.get_table(summary["output_name"])
        assert df is not None
        assert list(df.columns) == ["month", "returns"]
        assert len(df) == 3

    def test_dict_of_numpy_arrays_stored_as_table(self):
        store = AnalysisStore()
        result = {"x": np.array([1, 2, 3]), "y": np.array([4, 5, 6])}
        summary = json.loads(_capture_result(store, result, "my_arrays"))
        assert summary["kind"] == "table"
        assert summary["output_name"] == "my_arrays"
        df = store.get_table("my_arrays")
        assert list(df.columns) == ["x", "y"]

    def test_dict_of_scalars_still_stored_as_metrics(self):
        store = AnalysisStore()
        result = {"sharpe": 1.5, "cagr": 0.12}
        summary = json.loads(_capture_result(store, result, None))
        assert summary["kind"] == "metrics"
        assert store.get_metric("sharpe") == 1.5

    def test_plain_list_stored_as_table(self):
        store = AnalysisStore()
        result = [10, 20, 30, 40]
        summary = json.loads(_capture_result(store, result, "my_list"))
        assert summary["kind"] == "table"
        assert summary["columns"] == ["value"]
        df = store.get_table("my_list")
        assert len(df) == 4
        assert list(df["value"]) == [10, 20, 30, 40]

    def test_numpy_array_stored_as_table(self):
        store = AnalysisStore()
        result = np.array([1.1, 2.2, 3.3])
        summary = json.loads(_capture_result(store, result, None))
        assert summary["kind"] == "table"
        assert summary["columns"] == ["value"]


# ------------------------------------------------------------------
# plot tool
# ------------------------------------------------------------------


class TestPlotTool:
    def test_preserves_column_names(self):
        store = AnalysisStore()
        store.put_table(
            "monthly",
            pd.DataFrame({"month": ["Jan", "Feb"], "returns": [0.05, -0.02]}),
        )
        tools = build_analysis_tools(store)
        plot_tool = [t for t in tools if t.name == "plot"][0]
        result = json.loads(
            plot_tool.invoke(
                {
                    "data_ref": "monthly",
                    "chart_type": "bar",
                    "x_key": "month",
                    "y_key": "returns",
                    "title": "Monthly Returns",
                    "chart_name": "monthly_bar",
                }
            )
        )
        assert result["chart_ref"] == "monthly_bar"
        spec = store.get_chart("monthly_bar")
        assert spec["xKey"] == "month"
        assert spec["yKey"] == "returns"
        assert spec["data"][0]["month"] == "Jan"
        assert spec["data"][0]["returns"] == 0.05

    def test_compute_then_plot_workflow(self):
        """End-to-end: execute_python_code produces dict-of-lists, then plot references it."""
        store = AnalysisStore()
        store.put_table(
            "trades",
            pd.DataFrame(
                {
                    "symbol": ["AAPL", "GOOG", "AAPL"],
                    "pnl_pct": [5.0, -2.0, 3.0],
                }
            ),
        )
        tools = build_analysis_tools(store)
        exec_tool = [t for t in tools if t.name == "execute_python_code"][0]
        plot_tool = [t for t in tools if t.name == "plot"][0]

        exec_result = json.loads(
            exec_tool.invoke(
                {
                    "code": (
                        "grouped = trades.groupby('symbol')['pnl_pct'].sum()\n"
                        "result = {'symbol': grouped.index.tolist(), 'total_pnl': grouped.values.tolist()}"
                    ),
                    "input_refs": ["trades"],
                    "output_name": "pnl_by_symbol",
                }
            )
        )
        assert exec_result["kind"] == "table"
        assert exec_result["output_name"] == "pnl_by_symbol"

        plot_result = json.loads(
            plot_tool.invoke(
                {
                    "data_ref": "pnl_by_symbol",
                    "chart_type": "bar",
                    "x_key": "symbol",
                    "y_key": "total_pnl",
                    "title": "PnL by Symbol",
                    "chart_name": "pnl_bar",
                }
            )
        )
        assert plot_result["chart_ref"] == "pnl_bar"
        spec = store.get_chart("pnl_bar")
        assert spec["xKey"] == "symbol"
        assert spec["yKey"] == "total_pnl"
        assert len(spec["data"]) == 2


# ------------------------------------------------------------------
# _build_tool_schemas
# ------------------------------------------------------------------


class TestBuildToolSchemas:
    def test_produces_openai_format(self):
        store = AnalysisStore()
        tools = build_analysis_tools(store)
        schemas = _build_tool_schemas(tools)
        assert len(schemas) == 3
        for s in schemas:
            assert s["type"] == "function"
            assert "name" in s["function"]
            assert "description" in s["function"]
            assert "parameters" in s["function"]


# ------------------------------------------------------------------
# _parse_json
# ------------------------------------------------------------------


class TestParseJson:
    def test_valid_json(self):
        result = AnalysisPipelineOrchestrator._parse_json('{"a": 1}')
        assert result == {"a": 1}

    def test_json_in_markdown_fences(self):
        result = AnalysisPipelineOrchestrator._parse_json('```json\n{"a": 1}\n```')
        assert result == {"a": 1}

    def test_json_embedded_in_text(self):
        result = AnalysisPipelineOrchestrator._parse_json(
            'Here is the result: {"a": 1} done.'
        )
        assert result == {"a": 1}

    def test_invalid_returns_none(self):
        result = AnalysisPipelineOrchestrator._parse_json("no json here")
        assert result is None

    def test_empty_string_returns_none(self):
        result = AnalysisPipelineOrchestrator._parse_json("")
        assert result is None


# ------------------------------------------------------------------
# Pipeline stage progression
# ------------------------------------------------------------------


class TestPipelineRun:
    @pytest.mark.asyncio
    async def test_all_stages_execute_in_order(self):
        store = _make_store()
        nb = NotebookManager()
        llm = MagicMock()

        orch = AnalysisPipelineOrchestrator(llm, store, "test question", nb)

        executed = []
        for name, method_name in orch.STAGES:

            async def make_mock(n=name):
                executed.append(n)
                return None

            setattr(orch, method_name, make_mock)

        await orch.run()
        assert executed == [
            "data",
            "outline",
            "conflicts",
            "narrative",
            "chart",
            "compile",
        ]

    @pytest.mark.asyncio
    async def test_feedback_rewinds_to_data(self):
        store = _make_store()
        nb = NotebookManager()
        llm = MagicMock()

        orch = AnalysisPipelineOrchestrator(llm, store, "test", nb)

        call_counts: dict[str, int] = {}
        narrative_calls = 0

        for name, method_name in orch.STAGES:
            call_counts[name] = 0

            if name == "narrative":

                async def narrative_mock(n=name):
                    nonlocal narrative_calls
                    narrative_calls += 1
                    call_counts[n] = call_counts.get(n, 0) + 1
                    if narrative_calls == 1:
                        orch.sections = [{"title": "Test", "text": "partial"}]
                        return {
                            "sections": [{"title": "Test", "text": "partial"}],
                            "gaps": ["need SPY data"],
                        }
                    orch.sections = [{"title": "Test", "text": "complete"}]
                    return {
                        "sections": [{"title": "Test", "text": "complete"}],
                        "gaps": [],
                    }

                setattr(orch, method_name, narrative_mock)
            else:

                async def make_mock(n=name):
                    call_counts[n] = call_counts.get(n, 0) + 1
                    return None

                setattr(orch, method_name, make_mock)

        await orch.run()

        assert call_counts["data"] == 2
        assert call_counts["outline"] == 2
        assert call_counts["narrative"] == 2

    @pytest.mark.asyncio
    async def test_max_one_retry(self):
        store = _make_store()
        nb = NotebookManager()
        llm = MagicMock()

        orch = AnalysisPipelineOrchestrator(llm, store, "test", nb)

        narrative_calls = 0

        for name, method_name in orch.STAGES:
            if name == "narrative":

                async def always_gaps():
                    nonlocal narrative_calls
                    narrative_calls += 1
                    orch.sections = [{"title": "T", "text": "t"}]
                    return {
                        "sections": [{"title": "T", "text": "t"}],
                        "gaps": ["always gap"],
                    }

                setattr(orch, method_name, always_gaps)
            else:

                async def noop():
                    return None

                setattr(orch, method_name, noop)

        await orch.run()
        assert narrative_calls == 2
        assert orch.retries == 1

    @pytest.mark.asyncio
    async def test_stage_error_continues(self):
        store = _make_store()
        nb = NotebookManager()
        llm = MagicMock()

        orch = AnalysisPipelineOrchestrator(llm, store, "test", nb)

        executed = []

        for name, method_name in orch.STAGES:
            if name == "chart":

                async def boom():
                    raise RuntimeError("chart exploded")

                setattr(orch, method_name, boom)
            else:

                async def make_mock(n=name):
                    executed.append(n)
                    return None

                setattr(orch, method_name, make_mock)

        await orch.run()
        assert "chart" not in executed
        assert "data" in executed
        assert "narrative" in executed
        assert "compile" in executed

    @pytest.mark.asyncio
    async def test_events_emitted(self):
        store = _make_store()
        nb = NotebookManager()
        llm = MagicMock()

        events: list[tuple] = []

        async def capture_event(event_type, payload):
            events.append((event_type, payload))

        orch = AnalysisPipelineOrchestrator(
            llm, store, "test", nb, on_event=capture_event
        )

        for _, method_name in orch.STAGES:

            async def noop():
                return None

            setattr(orch, method_name, noop)

        await orch.run()

        timeline_events = [e for e in events if e[0] == StreamEventType.TIMELINE]
        assert len(timeline_events) >= 1
        labels = [json.loads(e[1])["label"] for e in timeline_events]
        assert any("Start" in lbl for lbl in labels)

        stage_starts = [e for e in events if e[0] == StreamEventType.STAGE_START]
        stage_ends = [e for e in events if e[0] == StreamEventType.STAGE_END]
        assert len(stage_starts) == len(orch.STAGES)
        assert len(stage_ends) == len(orch.STAGES)
        stage_names = [json.loads(e[1])["stage"] for e in stage_starts]
        assert "data" in stage_names
        assert "narrative" in stage_names
        assert "chart" in stage_names
        assert "compile" in stage_names


# ------------------------------------------------------------------
# _filter_chart_requests
# ------------------------------------------------------------------


class TestFilterChartRequests:
    def test_drops_empty_data_ref(self):
        store = _make_store()
        nb = NotebookManager()
        orch = AnalysisPipelineOrchestrator(MagicMock(), store, "test", nb)
        orch.chart_requests = [
            {"data_ref": "", "title": "Bad"},
            {"title": "No ref at all"},
        ]
        assert orch._filter_chart_requests() == []

    def test_keeps_valid_request(self):
        store = _make_store()
        nb = NotebookManager()
        orch = AnalysisPipelineOrchestrator(MagicMock(), store, "test", nb)
        orch.chart_requests = [
            {"data_ref": "trades", "title": "PnL Chart"},
        ]
        result = orch._filter_chart_requests()
        assert len(result) == 1
        assert result[0]["data_ref"] == "trades"

    def test_skips_already_charted(self):
        store = _make_store()
        store.put_chart("existing", {"chartType": "bar", "data_ref": "trades"})
        nb = NotebookManager()
        orch = AnalysisPipelineOrchestrator(MagicMock(), store, "test", nb)
        orch.chart_requests = [
            {"data_ref": "trades", "title": "PnL Chart"},
        ]
        assert orch._filter_chart_requests() == []

    def test_keeps_request_needing_computation(self):
        store = _make_store()
        nb = NotebookManager()
        orch = AnalysisPipelineOrchestrator(MagicMock(), store, "test", nb)
        orch.chart_requests = [
            {"data_ref": "monthly_pnl", "title": "Monthly PnL"},
        ]
        result = orch._filter_chart_requests()
        assert len(result) == 1

    def test_mixed_requests(self):
        store = _make_store()
        store.put_chart("eq_chart", {"chartType": "line", "data_ref": "trades"})
        nb = NotebookManager()
        orch = AnalysisPipelineOrchestrator(MagicMock(), store, "test", nb)
        orch.chart_requests = [
            {"data_ref": "trades", "title": "Already charted"},
            {"data_ref": "", "title": "No ref"},
            {"data_ref": "monthly_pnl", "title": "Needs computation"},
        ]
        result = orch._filter_chart_requests()
        assert len(result) == 1
        assert result[0]["data_ref"] == "monthly_pnl"


# ------------------------------------------------------------------
# _step_compile
# ------------------------------------------------------------------


class TestStepCompile:
    @pytest.mark.asyncio
    async def test_charts_injected_into_sections(self):
        store = _make_store()
        nb = NotebookManager()
        llm = MagicMock()

        orch = AnalysisPipelineOrchestrator(llm, store, "test", nb)
        orch.sections = [
            {"title": "Perf", "text": "good", "refs": ["trades"]},
            {"title": "Risk", "text": "ok", "refs": []},
        ]
        orch.chart_requests = [
            {"data_ref": "trades", "title": "PnL Chart", "_section_title": "Perf"},
        ]
        orch._charts_before_narrative = set()

        store.put_chart(
            "pnl_chart",
            {
                "chartType": "bar",
                "title": "PnL Chart",
                "data": [],
                "data_ref": "trades",
            },
        )

        await orch._step_compile()

        assert "pnl_chart" in orch.sections[0]["refs"]
        chart_blocks = [b for b in nb.blocks if b.kind == "chart"]
        assert len(chart_blocks) == 1

    @pytest.mark.asyncio
    async def test_unmatched_charts_go_to_first_section(self):
        store = _make_store()
        nb = NotebookManager()
        llm = MagicMock()

        orch = AnalysisPipelineOrchestrator(llm, store, "test", nb)
        orch.sections = [
            {"title": "Summary", "text": "text", "refs": []},
        ]
        orch.chart_requests = []
        orch._charts_before_narrative = set()

        store.put_chart(
            "mystery_chart", {"chartType": "line", "title": "X", "data": []}
        )

        await orch._step_compile()

        assert "mystery_chart" in orch.sections[0]["refs"]

    @pytest.mark.asyncio
    async def test_no_charts_no_error(self):
        store = _make_store()
        nb = NotebookManager()
        llm = MagicMock()

        orch = AnalysisPipelineOrchestrator(llm, store, "test", nb)
        orch.sections = [{"title": "A", "text": "b", "refs": []}]
        orch.chart_requests = []
        orch._charts_before_narrative = set()

        await orch._step_compile()
        assert orch.sections[0]["refs"] == []


# ------------------------------------------------------------------
# build_payload
# ------------------------------------------------------------------


class TestBuildPayload:
    def test_returns_blocks_and_index(self):
        store = _make_store()
        nb = NotebookManager()
        nb.add_text("Test", "body")

        orch = AnalysisPipelineOrchestrator(MagicMock(), store, "q", nb)
        payload = orch.build_payload()
        assert "blocks" in payload
        assert len(payload["blocks"]) >= 1
