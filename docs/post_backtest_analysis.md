# Post-Backtest Analysis Specification (Clear Draft)

This document defines how Alpha Agents should reason after a backtest completes, while
preserving strict traceability and minimizing hallucination risk.

## 1) Core Principle

The orchestrator must find the shortest path to a defensible answer to the user's
actual question. It should not maximize analysis coverage for its own sake.

K2 Think V2 is load-bearing for:

- financial plausibility judgment,
- sufficiency evaluation,
- intent classification,
- contradiction handling.

## 2) Architecture and Information Boundaries

### 2.1 Analysis Orchestrator (Reasoning Core)

The orchestrator never touches raw data. It reads:

- user intent,
- backtest metadata,
- `artifact.summary` outputs,
- optional metric registry.

Responsibilities:

1. Classify request intent.
2. Select and sequence analysis tasks.
3. Evaluate sufficiency after each task completion.
4. Detect conflicts across findings before final synthesis.
5. Produce report outline and synthesis narrative.

### 2.2 Task Executor Tier (Data Access Layer)

Only this tier can access raw tables and call sandbox primitives.

It has two execution modes:

1. **Dedicated Task Executor** (fixed-contract functions):
   - `run_performance_attribution()`
   - `run_drawdown_analysis()`
   - `run_transaction_cost_sensitivity()`
   - `run_robustness_check()`
2. **Flexible Executor Agent**:
   - used for open-ended investigations outside the 4 core tasks,
   - plans sub-steps autonomously using `run_python`, `get_schema`, and `plot`,
   - decides when sub-task evidence is sufficient.

### 2.3 Automatic Core-Task Execution (Deterministic Path)

The 4 core tasks above are **not** selected via agent tool-calling.
They run automatically after baseline backtest completion.

Execution trigger:

1. `run_backtest` produces canonical `BacktestResult`.
2. Backend pipeline immediately executes:
   - `run_performance_attribution`
   - `run_drawdown_analysis`
   - `run_transaction_cost_sensitivity`
   - `run_robustness_check`
3. Each task stores heavy outputs in backend memory and returns compact
   summaries + references.
4. Orchestrator consumes only summaries/refs for synthesis and planning.

### 2.4 Strict Boundary Rule

- Orchestrator reads only summaries and references, never raw data payloads.
- Executor is the only component that can touch raw data or call sandbox tools.
- Every report claim must map to `summary.claims[]` and valid refs.

This boundary is mandatory and prevents fabricated numbers.

## 3) Orchestrator Decision Process

### 3.1 Step A - Request Classification

Classify along two axes:

1. **Primary concern**
   - `validation`: "is this real?", "can I trust this?", "overfit?"
   - `explanation`: "why did this happen?", "what drove drawdowns?"
2. **Time orientation**
   - `forward`: deployment/live-trading concerns
   - `backward`: retrospective historical diagnosis

Task-selection policy:

- Core 4 tasks are auto-executed by pipeline; no dynamic gating for their execution.
- Classification is used to decide:
  - which findings to foreground in synthesis,
  - whether to run additional exploratory tasks via Flexible Executor.

Output contract:

```json
{
  "tasks": ["auto_core_tasks_completed"],
  "exploratory_questions": [],
  "reasoning": "one sentence explaining task choice"
}
```

`exploratory_questions` should contain targeted questions for the Flexible Executor.

### 3.2 Step B - Sufficiency Evaluation

After auto-core tasks complete (and after each exploratory run), evaluate:

1. **Question coverage**: can we directly answer the user's question with specific evidence?
2. **Conflict handling**: are directional conflicts identified and explained?

If all criteria pass, move to report assembly.
If criteria fail and budget remains, queue only the minimum next task needed.

## 4) Analysis Task Vocabulary

### 4.1 Core Tasks

- **Performance Attribution**
  - where returns came from,
  - factor and symbol-level contribution decomposition,
  - concentration of returns.
- **Drawdown Analysis**
  - major loss episodes,
  - sudden vs gradual decline,
  - recovery profile.
- **Transaction Cost Sensitivity**
  - break-even cost level,
  - turnover realism under deploy assumptions.
- **Robustness / Parameter Sensitivity**
  - stability across parameter ranges,
  - cliff-edge vs smooth degradation.

### 4.2 Flexible / Exploratory Tasking

Trigger when user asks a specific question that core tasks do not fully cover.
The orchestrator provides question + suggested approach; the flexible executor
chooses concrete computational steps.

## 5) AnalysisArtifact + Ref Contract (Demo-Simple)

### 5.1 Why refs are required

Keep heavy outputs in memory and pass refs in artifacts so payloads stay small.

### 5.2 Ref object contract

```json
{
  "ref_id": "ref_tbl_991",
  "kind": "table|chart|series|scalar",
  "chartType": "line|area|bar|histogram|scatter|heatmap|candlestick|boxplot|waterfall|treemap",
  "payload": {}
}
```

`chartType` is required when `kind = "chart"` and omitted otherwise.

### 5.3 Ref resolution API contract

- `GET /api/analysis/runs/{run_id}/refs/{ref_id}`

Response:

```json
{
  "ref_id": "ref_ch_144",
  "kind": "chart",
  "chartType": "waterfall",
  "payload": [{ "label": "AAPL", "value": 11.2 }]
}
```

## 6) AnalysisArtifact Contract

Every executor task returns a compact artifact:

```json
{
  "artifact_id": "a_023",
  "task_type": "performance_attribution",
  "title": "Performance attribution summary",
  "question": "Where did strategy returns come from?",
  "summary": {
    "summary_bullets": ["...", "..."],
    "claims": [
      {
        "text": "Top 5 symbols contributed 63% of total PnL.",
        "support": [
          { "kind": "scalar", "label": "top5_contribution_pct", "value": 63.0 }
        ],
        "refs": ["ref_ch_144", "ref_tbl_991"]
      }
    ]
  },
  "outputs": [
    {
      "kind": "table",
      "label": "symbol_contribution",
      "dataRef": "ref_tbl_991",
      "preview": {
        "columns": ["symbol", "pnl_pct"],
        "rows": [{ "symbol": "AAPL", "pnl_pct": 11.2 }]
      }
    },
    {
      "kind": "chart",
      "label": "contribution_waterfall",
      "chartRef": "ref_ch_144",
      "chartType": "waterfall",
      "preview": [{ "label": "AAPL", "value": 11.2 }]
    }
  ]
}
```

## 7) Notebook as Source of Truth

The notebook is append-only and chronological. Do not mutate old block IDs.

### 7.1 Block Kinds

- `backtest`: validated run summary.
- `metric`: scalar analysis output.
- `table`: dataframe-like output.
- `chart`: visualization from `plot`.
- `text`: narrative interpretation.
- `error`: execution error and retry status.

Note: current frontend contract supports
`backtest | metric | table | chart | text | error`.
If planning steps are needed before frontend type expansion, encode them as
`text` blocks with explicit planning titles.

### 7.2 Minimal Block Contract

```json
{
  "id": "blk_123",
  "kind": "metric|table|chart|text|error|backtest",
  "title": "Rolling 60d Volatility",
  "dataRef": "df_vol_7",
  "content": {}
}
```

### 7.3 Chart Block Requirements

Chart blocks must include full graph specification:

```json
{
  "id": "blk_chart_001",
  "kind": "chart",
  "title": "Rolling Volatility",
  "dataRef": "chart_rolling_vol_001",
  "content": {
    "chartType": "line",
    "xKey": "label",
    "yKey": "value",
    "data": [
      { "label": "2026-01", "value": 22.4 },
      { "label": "2026-02", "value": 21.4 }
    ]
  }
}
```

Supported types: `line`, `area`, `bar`, `histogram`, `scatter`, `heatmap`,
`candlestick`, `boxplot`, `waterfall`, `treemap`.

## 8) Report Assembly Flow

After sufficiency is reached:

1. **Create report outline**
   - select sections and artifact IDs.
2. **Run contradiction detection**
   - scan selected artifacts for directional conflicts.
   - if conflict exists, include and interpret it in the narrative.
3. **Write synthesis narrative**
   - every claim must map to artifact claims + refs.
4. **Render payload**
   - backend resolves refs into output objects,
   - backend does not do analysis or narrative generation.

Example outline object:

```json
{
  "report_outline": [
    { "section": "Executive Summary", "artifact_ids": ["a_010", "a_023"] },
    { "section": "Performance", "artifact_ids": ["a_005", "a_006"] },
    { "section": "Risk & Drawdowns", "artifact_ids": ["a_011"] }
  ],
  "primary_charts": ["ch_101", "ch_144"],
  "primary_tables": ["df_501", "df_991"]
}
```

## 9) Frontend Hydration Policy

1. Notebook/report blocks should include small `content.preview` when possible.
2. Full table/chart data should be fetched via `dataRef/chartRef` resolution.
3. Frontend may render preview immediately, then hydrate full data lazily.
4. Missing/expired refs must render explicit error state, not silent fallback.

## 10) Reliability, Budgets, and Validation

### 9.1 Executor Self-Correction Loop

When `run_python` fails:

1. Capture error type, message, and compact traceback.
2. Retry with corrected code using schema context.
3. Stop after 2-3 attempts.
4. If still failing, emit `error` block and continue with graceful narrative.

Retries and failures must be visible in notebook blocks.

### 9.2 Exploration Budget Limits

- max analysis iterations per request: `8`
- max tool calls per request: `20`
- max consecutive non-progress steps: `2`

Non-progress means no useful block emitted and no new evidence for conclusions.

On budget exhaustion:

- stop gracefully,
- emit notebook status with reason,
- produce best-effort report with explicit uncertainty (or state insufficient evidence).

### 9.3 Report Validation Rules

- unknown `supportingBlockIds` -> reject conclusion and emit `error` block.
- failed report validation -> do not emit partial report; return error + remediation.
- unresolved true conflict -> include explicitly in final report.

## 11) Sandbox Primitive Reference

- `run_python(code)`: pandas/numpy style analysis on authorized in-memory dataframes.
- `get_schema()`: tables, columns, dtypes, counts, metadata (schema only).
- `plot(data)`: chart payload generation with full graph spec.

## 12) Implementation Checklist

1. Add deterministic post-backtest pipeline that auto-runs the 4 core tasks.
2. Enforce orchestrator/executor data boundary in code and tests.
3. Standardize all task outputs to `AnalysisArtifact` with `ref_id` outputs.
4. Implement in-memory ref store + ref resolution API contracts.
5. Keep notebook append-only with required block metadata.
6. Keep block kinds aligned with current frontend (`plan` -> `text` for now).
7. Gate report emission on sufficiency + validation.
8. Add contradiction detection between outline and synthesis steps.
9. Enforce exploration budgets and explicit graceful-degradation behavior.
