"""LLM-callable tools for post-backtest analysis.

These tools are session-scoped: created via ``build_analysis_tools(store)``
which binds each tool to a specific ``AnalysisStore`` instance.  They are
NOT added to the global ``ALL_TOOLS`` list.

Tools:
- ``get_schema``: discover available data in the store
- ``execute_python_code``: run pandas/numpy code on store tables
- ``plot``: create a chart from a store table
"""

from __future__ import annotations

import json
import logging
from typing import Any

import numpy as np
import pandas as pd
from langchain_core.tools import tool

from alpha_agents.analysis.store import SCHEMA_PREVIEW_ROWS, AnalysisStore
from alpha_agents.sandbox import (
    build_restricted_namespace,
    execute_in_sandbox,
    validate_ast,
)

logger = logging.getLogger(__name__)

VALID_CHART_TYPES = frozenset(
    {
        "line",
        "area",
        "bar",
        "histogram",
        "scatter",
        "heatmap",
        "candlestick",
        "boxplot",
        "waterfall",
        "treemap",
    }
)


def _capture_result(
    store: AnalysisStore,
    result: Any,
    output_name: str | None,
) -> str:
    """Store the execution result and return a JSON summary."""
    if isinstance(result, pd.DataFrame):
        name = output_name or f"computed_{len(store.list_tables()) + 1}"
        store.put_table(name, result)
        head = result.head(SCHEMA_PREVIEW_ROWS).to_dict(orient="records")
        return json.dumps(
            {
                "output_name": name,
                "kind": "table",
                "rows": len(result),
                "columns": list(result.columns),
                "head": head,
            },
            default=str,
        )

    if isinstance(result, pd.Series):
        df = result.reset_index()
        df.columns = ["index", "value"] if len(df.columns) == 2 else list(df.columns)
        name = output_name or f"computed_{len(store.list_tables()) + 1}"
        store.put_table(name, df)
        head = df.head(SCHEMA_PREVIEW_ROWS).to_dict(orient="records")
        return json.dumps(
            {
                "output_name": name,
                "kind": "table",
                "rows": len(df),
                "columns": list(df.columns),
                "head": head,
            },
            default=str,
        )

    if isinstance(result, dict) and any(
        isinstance(v, (list | np.ndarray | pd.Index)) for v in result.values()
    ):
        df = pd.DataFrame(result)
        name = output_name or f"computed_{len(store.list_tables()) + 1}"
        store.put_table(name, df)
        head = df.head(SCHEMA_PREVIEW_ROWS).to_dict(orient="records")
        return json.dumps(
            {
                "output_name": name,
                "kind": "table",
                "rows": len(df),
                "columns": list(df.columns),
                "head": head,
            },
            default=str,
        )

    if isinstance(result, dict):
        for k, v in result.items():
            if isinstance(v, int | float | str):
                store.put_metric(str(k), v)
        return json.dumps(
            {
                "kind": "metrics",
                "values": {
                    str(k): v
                    for k, v in result.items()
                    if isinstance(v, int | float | str)
                },
            }
        )

    if isinstance(result, (list | np.ndarray)):
        df = pd.DataFrame({"value": result})
        name = output_name or f"computed_{len(store.list_tables()) + 1}"
        store.put_table(name, df)
        head = df.head(SCHEMA_PREVIEW_ROWS).to_dict(orient="records")
        return json.dumps(
            {
                "output_name": name,
                "kind": "table",
                "rows": len(df),
                "columns": list(df.columns),
                "head": head,
            },
            default=str,
        )

    if isinstance(result, int | float):
        name = output_name or f"computed_metric_{len(store.list_metrics()) + 1}"
        store.put_metric(name, result)
        return json.dumps(
            {
                "output_name": name,
                "kind": "metric",
                "value": result,
            }
        )

    return json.dumps(
        {
            "error": f"Unsupported result type: {type(result).__name__}",
            "hint": "Assign a DataFrame, Series, dict, list, or scalar to 'result'.",
        }
    )


def build_analysis_tools(store: AnalysisStore) -> list:
    """Create analysis tool instances bound to a specific AnalysisStore.

    Returns LangChain ``@tool`` objects ready for use with the LLM.
    The ``@tool`` decorator is used inside the factory so each tool
    captures ``store`` via closure — same pattern as the global tools
    but session-scoped.
    """

    @tool
    def get_schema() -> str:
        """Get the schema of all available data in the analysis store.

        Returns table names with column types, row counts, and 3-row previews.
        Returns chart names with chart type and data point count.
        Returns metric names with current values.
        Call this first to understand what data is available before writing code.
        """
        return json.dumps(store.schema(), default=str)

    @tool
    def execute_python_code(
        code: str,
        input_refs: list[str],
        output_name: str | None = None,
    ) -> str:
        """Execute Python analysis code on data from the analysis store.

        The code runs in a restricted sandbox. pandas and numpy are ALREADY
        imported as ``pd`` and ``np`` — do NOT write import statements.
        Any import will be rejected. Just use pd and np directly.

        Input DataFrames are ALREADY available as variables matching their
        store names — do NOT load them with read_csv, read_pickle, or any
        file I/O. Just use the variable name directly.

        Assign output to a variable named ``result``:
        - pd.DataFrame -> stored as new table, returns schema summary
        - dict of lists/arrays -> converted to DataFrame and stored as table
          (ideal for chart data, e.g. result = {"month": [...], "returns": [...]})
        - list or np.ndarray -> stored as single-column table
        - pd.Series -> converted to DataFrame and stored as table
        - scalar (int/float) -> stored as metric, returns value
        - dict of scalars -> stored as metric(s), returns values

        Example:
            code: "result = trades.groupby('symbol')['pnl_pct'].sum()"
            input_refs: ["trades"]
            This works because 'trades' is injected as a pd.DataFrame variable.

        Args:
            code: Python code. Reference input data by variable names
                  matching input_refs. Do NOT use file I/O — variables are
                  pre-loaded. Assign output to ``result``.
            input_refs: Store names to load as variables
                        (e.g. ["trades", "equity_curve"]).
            output_name: Optional name for the output. Auto-generated if omitted.
        """
        violations = validate_ast(code)
        if violations:
            return json.dumps(
                {"error": "Code validation failed", "violations": violations}
            )

        inputs: dict[str, Any] = {}
        for ref in input_refs:
            tbl = store.get_table(ref)
            if tbl is None:
                return json.dumps({"error": f"Table '{ref}' not found in store"})
            inputs[ref] = tbl

        namespace = build_restricted_namespace(**inputs)

        try:
            execute_in_sandbox(code, namespace)
        except Exception as exc:
            return json.dumps(
                {
                    "error": "Execution failed",
                    "error_type": type(exc).__name__,
                    "message": str(exc),
                }
            )

        captured = namespace.get("result")
        if captured is None:
            return json.dumps({"error": "No 'result' variable found after execution"})

        return _capture_result(store, captured, output_name)

    @tool
    def plot(
        data_ref: str,
        chart_type: str,
        x_key: str,
        y_key: str,
        title: str,
        chart_name: str | None = None,
    ) -> str:
        """Create a chart visualization from data in the analysis store.

        Reads a table from the store and creates a chart specification that
        the frontend renders. The chart is stored for report assembly.

        Args:
            data_ref: Name of the table in the store to visualize.
            chart_type: One of: line, area, bar, histogram, scatter, heatmap,
                        candlestick, boxplot, waterfall, treemap.
            x_key: Column name for x-axis.
            y_key: Column name for y-axis.
            title: Human-readable chart title.
            chart_name: Optional name for the chart. Auto-generated if omitted.
        """
        if chart_type not in VALID_CHART_TYPES:
            return json.dumps(
                {
                    "error": f"Invalid chart_type '{chart_type}'",
                    "valid": sorted(VALID_CHART_TYPES),
                }
            )

        df = store.get_table(data_ref)
        if df is None:
            return json.dumps({"error": f"Table '{data_ref}' not found in store"})

        if x_key not in df.columns:
            return json.dumps(
                {"error": f"Column '{x_key}' not found in table '{data_ref}'"}
            )
        if y_key not in df.columns:
            return json.dumps(
                {"error": f"Column '{y_key}' not found in table '{data_ref}'"}
            )

        data_records = df[[x_key, y_key]].to_dict(orient="records")

        spec: dict[str, Any] = {
            "chartType": chart_type,
            "title": title,
            "xKey": x_key,
            "yKey": y_key,
            "data": data_records,
        }

        name = chart_name or f"chart_{len(store.list_charts()) + 1}"
        store.put_chart(name, spec)

        return json.dumps(
            {
                "chart_ref": name,
                "chartType": chart_type,
                "title": title,
                "data_points": len(data_records),
            }
        )

    return [get_schema, execute_python_code, plot]
