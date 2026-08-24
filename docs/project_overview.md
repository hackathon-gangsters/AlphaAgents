# Alpha Agents Project Overview

Alpha Agents is a personal quant copilot powered by K2 Think V2. The product turns
plain-English ideas into quantitative workflows that combine validated computation
with flexible model-driven analysis.

## Core Architectural Principle

Build a hybrid agent:

- **Validated backtest engine as ground truth** for deterministic strategy runs.
- **K2 Think V2 as reasoning layer** that explores, computes, and explains using
  sandbox primitives.

The model decides what to compute and why. The platform enforces safety,
reproducibility, and contract correctness.

## End-to-End Reasoning Chain

Every user interaction should run through one connected chain where each step
becomes the context for the next:

1. Plain-English Idea
2. Planner (formalize assumptions, resolve ambiguity)
3. Backtest (validated engine)
4. Diagnostics (open sandbox reasoning over results)
5. Guided Improvements (hypothesis-first strategy variations)
6. Reproducible Report (full reasoning and evidence trail)

The chain is stateful across the session. K2 Think V2 should not operate as
isolated stateless calls.

## Sandbox Tool Primitives

For diagnostics and follow-up analysis, support model-driven computation through
the following primitives:

- `run_python(code)`
  - Runs pandas/numpy style analysis on authorized in-memory dataframes.
  - Returns typed output (scalar, table, series, or object) and optional `dataRef`.
- `get_schema()`
  - Returns available tables/dataframes, columns, dtypes, row counts, and key metadata.
- `plot(data)`
  - Creates chart-ready output from computed results and returns a chart block payload.
- `save_to_report(label, value, rationale)`
  - Marks a conclusion as report-worthy during agent reasoning.
  - Must include explicit rationale and references to supporting block ids.

## Analysis Notebook Artifact (UI + API)

Display output should be driven by tool calls. The notebook is a chronological
sequence of renderable blocks emitted by the orchestrator.

### Block types

- `backtest`: validated run summary (metrics/equity/drawdown/trades)
- `metric`: scalar results from analysis code
- `table`: dataframe-like outputs (including covariance/correlation matrices)
- `chart`: visual outputs emitted by `plot(...)`
- `text`: model narrative or interpretation
- `error`: surfaced sandbox execution errors and retry status

### Minimal block contract

```json
{
  "id": "blk_123",
  "kind": "metric|table|chart|text|error|backtest",
  "title": "Rolling 60d Volatility",
  "sourceTool": "run_python",
  "dataRef": "df_vol_7",
  "content": {},
  "rationale": "Used to test volatility clustering hypothesis",
  "createdAt": "2026-02-28T12:34:56Z"
}
```

### Agent-managed finalization contract

The notebook remains the source of truth for analysis. Report assembly happens at
finalization time by the orchestrator, based on notebook evidence and
`save_to_report` signals collected during reasoning.

```json
{
  "blocks": [
    {
      "id": "blk_chart_001",
      "kind": "chart",
      "title": "Rolling Volatility",
      "sourceTool": "plot",
      "dataRef": "chart_rolling_vol_001",
      "rationale": "Visualize regime shifts",
      "createdAt": "2026-02-28T12:34:56Z",
      "content": {}
    }
  ],
  "finalization": {
    "ready": false,
    "reason": "Need at least one explicit conclusion with supporting evidence."
  }
}
```

Rules:

- `blocks` is the canonical analysis timeline and must stay chronological.
- `save_to_report` is an internal reasoning signal, not a user workflow step.
- Final report claims must reference valid notebook `supportingBlockIds`.
- Frontend should treat report generation as agent/orchestrator-owned.

### Chart block contract (explicit graph instruction)

`chart` blocks must include a graph specification in `content` so the frontend can
render exactly what the model intends:

```json
{
  "id": "blk_chart_001",
  "kind": "chart",
  "title": "Rolling Volatility",
  "sourceTool": "plot",
  "dataRef": "chart_rolling_vol_001",
  "content": {
    "chartType": "line|area|bar|histogram|scatter|heatmap|candlestick|boxplot|waterfall|treemap",
    "xKey": "label",
    "yKey": "value",
    "data": [
      { "label": "2026-01", "value": 22.4 },
      { "label": "2026-02", "value": 21.4 }
    ]
  },
  "rationale": "Visualize volatility regime shifts after backtest.",
  "createdAt": "2026-02-28T12:34:56Z"
}
```

### Rendering behavior

- `run_python` outputs can auto-render as metric/table blocks.
- `plot` explicitly creates chart blocks and declares the requested graph type in data.
- Supported quant chart types include line/area trends, bar/histogram comparisons,
  scatter plots, covariance heatmaps, candlesticks, boxplots, waterfalls, and treemaps.
- `save_to_report` marks selected findings as report-worthy during reasoning.
- Final user-facing report references block ids for traceability.

### Notebook interaction model (product intent)

The analysis notebook is a working lab: a full chronological timeline of tool
outputs (including intermediate results and retries/errors). It should display the
agent's planning/thinking artifacts as blocks, not hide them.

The final report is a separate, user-facing artifact generated when the agent
judges that exploration is sufficient to conclude.

Validation checks are guardrails at emission time (schema/reference integrity),
not the primary driver of when to stop exploring.

### `save_to_report` usage guidance

Use `save_to_report` for high-confidence, decision-grade findings only. Avoid
marking every intermediate step. Each saved finding should capture:

- `label`: concise claim title
- `value`: claim payload/summary value
- `rationale`: why this claim is valid
- `supportingBlockIds`: notebook block ids that provide evidence

Saved findings are internal to orchestration and should preserve auditability
through block ids, rationale, and timestamps.

### Notebook UI expectations for report assembly

- Keep chronological notebook rendering by block kind.
- Render planning/thinking steps as first-class notebook blocks.
- Keep exploration charts/tables/metrics visible in notebook context.
- Do not require user curation actions to finalize report composition.
- Show final report artifact when agent finalization trigger is satisfied.

### Final report artifact contract

When the agent decides analysis is sufficient, orchestrator should emit a
separate report artifact compiled from notebook evidence:

```json
{
  "type": "report",
  "payload": {
    "reportId": "rpt_20260228_001",
    "title": "Backtest Diagnostics Report",
    "generatedAt": "2026-02-28T12:40:00Z",
    "sections": [
      {
        "id": "sec_001",
        "title": "Key Findings",
        "findingIds": ["finding_001", "finding_002"]
      }
    ],
    "findings": [
      {
        "id": "finding_001",
        "label": "Drawdown driven by high-vol regime",
        "value": "High-vol periods explain 72% of drawdown depth",
        "rationale": "Consistent across regime table and rolling vol chart.",
        "supportingBlockIds": ["blk_table_004", "blk_chart_001"]
      }
    ],
    "trace": {
      "runIds": ["run_20260228_001"],
      "notebookBlockIds": ["blk_table_004", "blk_chart_001"]
    }
  }
}
```

The final report should never include unsupported claims; all claims must map to
existing notebook block ids.

### Backend orchestration flow (notebook -> final report)

Use this sequence for deterministic assembly:

1. **Receive user prompt**
   - Create/lookup `session_id`.
   - Load prior notebook context.

2. **Run analysis tools and append notebook blocks**
   - Emit `analysis_notebook.blocks[]` entries in chronological order.
   - Do not mutate old block ids; append new ids only.
   - Include `sourceTool`, `createdAt`, and `rationale` whenever possible.

3. **Mark report-worthy conclusions during reasoning**
   - Use `save_to_report(label, value, rationale)` internally for conclusion signals.
   - Capture `supportingBlockIds` for each conclusion candidate.
   - Keep these references in orchestration state (backend-owned).

4. **Return incremental notebook payload**
   - Response includes appended `blocks[]` (thinking + analysis trace).
   - Frontend re-renders notebook timeline from `blocks[]`.

5. **Evaluate agent-owned finalization policy**
   - Trigger is orchestrator decision, not manual user curation.
   - Primary question: "Do I need more exploration to support a defensible conclusion?"
   - If yes, continue analysis tool calls and append notebook blocks.
   - If no, proceed to report generation.

6. **Emit report artifact with full trace**
   - Include `findings`, `sections`, and `trace` (`runIds`, `notebookBlockIds`).
   - Report payload should be reproducible from notebook evidence.

### Failure handling rules for orchestration

- If `supportingBlockIds` contain unknown ids, reject the corresponding conclusion
  and emit an `error` notebook block with actionable message.
- If final report validation fails, do not emit partial report artifact; return
  notebook `error` block plus remediation guidance.

### Exploration limits (anti-infinite-loop policy)

Agent finalization remains judgment-driven, but orchestration must enforce hard
budgets to prevent unbounded exploration:

- Max analysis iterations per request (recommended: 8).
- Max tool calls per request (recommended: 20).
- Max wall-clock analysis time per request (recommended: 60s-120s).
- Max consecutive non-progress steps (recommended: 2), where "non-progress" means
  no new useful block or no new evidence for conclusions.

If any budget is reached:

- Stop exploration gracefully.
- Emit an `analysis_notebook` update with a clear reason in metadata.
- Either generate a "best-effort" report with uncertainty notes, or return an
  explicit "insufficient evidence to finalize" conclusion.

## Reliability and Self-Correction Loop

When `run_python` fails:

1. Capture error type, message, and compact traceback.
2. Feed error context and available schema back to K2 Think V2.
3. Retry with bounded attempts (for example 2-3 retries).
4. If retries fail, emit an `error` block and continue with graceful narrative.

This loop must be visible in timeline/notebook metadata for auditability.

## Safety and Governance Requirements

- Sandbox execution isolation (no unrestricted host access).
- Resource limits (time, memory, CPU).
- Strict package allowlist for analysis runtime.
- Input/code validation before execution.
- Full per-step logging: tool name, args, code hash, output hash, errors.
- Deterministic backtest path remains separate from open-ended diagnostics.

## Implementation Roadmap

### Phase 1: Backtest foundation

- Ensure validated backtest and diagnostics tools are fully implemented.
- Align prompts, orchestrator behavior, and tests to existing tool registry.

### Phase 2: Sandbox diagnostics primitives

- Add `run_python`, `get_schema`, `plot`, `save_to_report`.
- Introduce retry/error loop and timeline capture.

### Phase 3: Notebook artifact model

- Add `analysis_notebook` payload and block rendering in frontend.
- Keep legacy artifact views during migration.

### Phase 4: Guided improvements

- Add hypothesis-driven variant generation and comparison reports.
- Preserve reproducibility via run ids and block references.
