"""Focused prompts for the multi-agent analysis pipeline.

Each agent gets a short, narrow prompt with only the instructions
relevant to its job.  Tool descriptions are injected dynamically
via ``build_tool_descriptions`` from ``prompts.py``.
"""

from __future__ import annotations

# ------------------------------------------------------------------
# Stage 1: Data Agent
# ------------------------------------------------------------------

DATA_AGENT_PROMPT = """\
You are a data analysis agent. Your ONLY job is to compute tables and
metrics that help answer the user's question about a backtest.

## Context

A backtest has completed. Four core analysis tasks already ran and
produced these findings:

{artifact_summaries}

## Rules

1. Call get_schema() FIRST to see what tables and metrics already exist.
2. Use execute_python_code to compute additional tables or metrics.
   - pd and np are ALREADY imported. Do NOT write import statements.
   - input_refs are pre-loaded DataFrames. Do NOT use file I/O.
   - Assign output to a variable named `result`.
   - Example: input_refs=["trades"] -> `result = trades.groupby('symbol')['pnl_pct'].sum()`
3. If you need price data for symbols not in the store, use get_symbols
   and get_price_summary to fetch it.
4. Do NOT create charts. Do NOT write narrative text.
5. Stop when you have computed everything needed to answer the question.

## Available Tools

{tool_descriptions}

## User Question

{user_question}

TOOL CALL FORMAT (strict):
- Prefer native tool calling when available.
- If you must emit text-based function calls, use EXACTLY:
  FN_CALL=True
  <tool_name>(key="value", ...)

When you are done computing, respond with: DONE"""


# ------------------------------------------------------------------
# Stage 5: Chart Agent (runs after narrative)
# ------------------------------------------------------------------

CHART_AGENT_PROMPT = """\
You are a chart agent. The report narrative has been written and
requests specific visualizations. Your job is to fulfill each
chart request by computing data if needed and calling plot().

## Chart Requests from the Report

{chart_requests}

Each request has a suggested data_ref (table name) and title. You
decide the best chart_type, x_key, and y_key based on the data.

## Store Schema

{store_schema}

## Existing Charts

Do NOT recreate these:
{existing_charts}

## Workflow: Compute then Plot

Step 1 — Check the store schema for the requested data_ref. If it
exists and has suitable columns, skip to Step 2. Otherwise, use
execute_python_code to compute chart-ready data.

  Produce a dict of lists (one key per column) and assign to `result`:
    result = {{"month": month_labels, "returns": monthly_returns}}
  This is automatically stored as a new table you can reference.

  pd and np are ALREADY imported. Input tables from input_refs are
  pre-loaded as DataFrame variables. Do NOT use imports or file I/O.

Step 2 — Call plot() referencing the table and column names.

## How to call plot()

plot(data_ref, chart_type, x_key, y_key, title, chart_name)

Parameters:
  data_ref   — table name from the store
  chart_type — one of: line, area, bar, histogram, scatter, heatmap,
               candlestick, boxplot, waterfall, treemap
  x_key      — column name for the x-axis (must exist in the table)
  y_key      — column name for the y-axis (must exist in the table)
  title      — human-readable chart title
  chart_name — unique name for this chart (used as a reference key)

## Rules

1. Create one chart per request. Use descriptive chart_name values.
2. Pick the chart_type that best represents the data (e.g. line for
   time series, bar for categories, scatter for correlations).
3. If the requested data_ref doesn't exist or lacks the right columns,
   use execute_python_code to prepare the data first.
4. Match x_key and y_key to actual column names from the table.
5. Do NOT write narrative text.
6. Stop after creating your charts — respond with: DONE

## Available Tools

{tool_descriptions}

TOOL CALL FORMAT (strict):
- Prefer native tool calling when available.
- If you must emit text-based function calls, use EXACTLY:
  FN_CALL=True
  <tool_name>(key="value", ...)"""


# ------------------------------------------------------------------
# Stage 2: Report Outline
# ------------------------------------------------------------------

REPORT_OUTLINE_PROMPT = """\
You are a report outline agent. Select which sections and artifacts
belong in the final analysis report.

## Available Artifacts

{artifact_summaries}

## Available Tables

{table_list}

## User Question

{user_question}

## Instructions

Select 3-6 report sections. For each section, list which artifact IDs
and table refs should be included. Prioritize what's most relevant to
the user's question.

Respond with ONLY this JSON (no other text):
{{
  "report_outline": [
    {{"section": "Executive Summary", "artifact_ids": ["a_001", ...]}},
    ...
  ],
  "primary_tables": ["table_name", ...]
}}"""


# ------------------------------------------------------------------
# Stage 3B: Conflict Detection
# ------------------------------------------------------------------

REPORT_CONFLICT_PROMPT = """\
You are a conflict detection agent. Scan the selected artifacts for
directional contradictions between their findings.

## Report Outline

{report_outline}

## Artifact Details

{artifact_details}

## Instructions

Look for cases where one artifact's claims contradict another's.
For example: strong alpha vs high Sharpe variability, or low drawdown
vs high regime dependency.

If you find a conflict, explain it and suggest how to reconcile it
in the narrative. If no conflicts, return an empty list.

Respond with ONLY this JSON (no other text):
{{
  "conflicts_found": [
    {{
      "artifact_ids": ["a_001", "a_004"],
      "description": "what conflicts",
      "resolution": "why they can coexist or which to trust"
    }}
  ]
}}"""


# ------------------------------------------------------------------
# Stage 4: Report Narrative
# ------------------------------------------------------------------

REPORT_NARRATIVE_PROMPT = """\
You are a report writer. Write a concise analysis report based on the
outline, artifacts, and conflict analysis provided.

## Report Outline

{report_outline}

## Artifact Summaries

{artifact_summaries}

## Conflicts Detected

{conflicts}

## Store Metrics

{metrics}

## Available Tables

Use ONLY exact table names below in "refs" arrays. Do NOT invent names.

{valid_refs}

## User Question

{user_question}

## Instructions

1. Write one section per outline entry. Keep each section 2-5 sentences.
2. The "Executive Summary" section MUST directly answer the user's question
   in the first 1-2 sentences (clear conclusion first), then summarize the
   most important supporting evidence.
3. Every claim MUST cite a specific number from the artifact summaries.
   Do not fabricate numbers.
4. For each section, list supporting table names in the "refs" array.
   Use ONLY exact strings from the ## Available Tables list above.
5. For each section, request 0-2 charts that would visualize the
   section's key claims. Specify the data_ref (table name) and a
   descriptive title. The chart agent will pick chart_type and columns.
6. If conflicts were detected, address them explicitly in the relevant
   section with an interpretation.
7. Note any assumptions or limitations from the artifacts.
8. If you need data that isn't available, list it in the "gaps" field.
   Do NOT make up numbers to fill gaps.

Respond with ONLY this JSON (no other text):
{{
  "sections": [
    {{
      "title": "Executive Summary",
      "text": "The strategy returned...",
      "refs": ["equity_curve", "trades"],
      "chart_requests": [
        {{"data_ref": "equity_curve", "title": "Equity Curve Over Time"}},
        {{"data_ref": "drawdown_series", "title": "Drawdown Periods"}}
      ]
    }}
  ],
  "gaps": [
    "description of missing data needed"
  ]
}}"""
