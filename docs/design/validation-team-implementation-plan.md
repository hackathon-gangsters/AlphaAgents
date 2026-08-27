# Validation Team Implementation Plan

**Status: implementation handoff — Phases 0–7 complete; Phase 8 is ready for
live workflow-image verification (2026-08-27).**

This document turns the target [Validation Team design](validation-team.md)
into a file-by-file implementation plan for the current `agent_runtime`.
It also identifies which parts of the previous `alpha_agents` backtest and
post-backtest analysis are suitable for reuse.

The intended reader is an implementation agent or engineer who needs enough
repository context to begin work without first reconstructing the architecture.
Where this document and the target design differ, the target design owns the
product behavior and this document owns the recommended implementation order.

## Implementation Status and Next Handoff

Phases 0–7 are complete. Phase 8's code and offline tests pin and verify the
workflow image's Yahoo dependency, forward bounded Yahoo timeout/retry
configuration into each sandbox, keep Redis off the sandbox network, emit
validation lifecycle traces, and provide an opt-in explicitly dated Yahoo
smoke test. The remaining handoff is one live run through an available Docker
daemon and configured runtime stack.

Completed artifacts:

- `agent_runtime/workflow/validation/models.py` defines strict, frozen
  Pydantic contracts for `FrozenHypothesis`, `ExperimentSpec`, planner-owned
  `MarketDataRequest`, preregistered variants, `PortfolioSpec`, and typed
  `InvestigatorReport` responses. `ExperimentSpec` verifies the strategy-source
  hash and derives `spec_hash` from canonical JSON.
- `agent_runtime/tests/fixtures/validation.py` provides one complete momentum
  hypothesis and planner-selected experiment specification. Its strategy and
  specification hashes are golden values, so serialization changes are
  intentional and reviewable.
- `agent_runtime/tests/test_validation_models.py` proves JSON round trips,
  stable canonical hashing, structured errors for unknown or missing fields,
  and that Antigravity's local `ToolRunner` coerces a JSON object into an
  `ExperimentSpec`-annotated custom-tool argument and returns JSON-safe data.
  The test makes no external data or model call.
- `agent_runtime/workflow/agents.py` now has
  `run_agent_with_response_model(...)`. It captures one directly invoked
  agent's final JSON response, validates it as a Pydantic model, and gives only
  that response one repair attempt. Phase 5 should use this per-investigator
  boundary instead of attempting to identify named subagent final responses in
  the orchestrator transcript.
- `JobSpec.workflow_kind` is an enum with `analyst` as its default. Validation
  jobs require a typed `ValidationJobRequest` containing `FrozenHypothesis`,
  while analyst job submission remains unchanged.
- `agent_runtime/backtest` is a standalone package with strict engine/result
  contracts, normalized/hashable market snapshots, in-memory and Yahoo Finance
  providers, parameterized strategy execution, deterministic next-open
  simulation, explicit accounting series, and metrics with unit-bearing names.
  It imports nothing from `alpha_agents`.
- The strategy sandbox requires `generate_signals(data, parameters)`, rejects
  obvious future-looking expressions, enforces prefix invariance under a
  wall-clock and per-process memory limit, and accepts either explicit signal
  strings or long-only boolean signals.
- `agent_runtime/tests/test_backtest_engine.py` verifies deterministic
  in-memory execution, terminal fee accounting, symbol-specific next-trading
  dates, look-ahead rejection, and one-call stable Yahoo normalization.
- `agent_runtime/workflow/validation/experiment.py` validates frozen specs,
  acquires and validates exactly one provider snapshot, executes the baseline,
  benchmark, and every preregistered variant, and maps the completed runs into
  immutable core evidence. It retries transient execution failures against the
  same snapshot and returns structured insufficient evidence without partial
  core results when the retry budget is exhausted.
- `ValidationExperimentRunner` owns job-local `(experiment_id, spec_hash)`
  idempotency. `agent_runtime/tests/test_validation_experiment.py` covers
  one-snapshot execution, independently calculated benchmark and variant
  metrics, idempotency collisions, retries, and structured exhaustion.
- `agent_runtime/workflow/validation/calculations.py` contains pure typed
  attribution, rolling-performance, concentration, drawdown-episode, tail,
  worst-period, parameter-variant, subperiod, and execution-assumption
  calculations. It imports no agent, prompt, report, or backtest-execution
  code.
- `ValidationRunContext` keeps completed core evidence immutable and appends
  only typed derived evidence. Its SHA-256 ID canonically binds the calculation
  name, experiment ID, spec hash, constrained parameters, and source paths;
  repeated calls reuse the prior analysis.
- `ValidationInvestigatorTools` exposes all nine constrained Phase 3 wrappers.
  It accepts no raw arrays or source code, cannot access an engine or provider,
  and cannot rerun an experiment or modify core evidence.
- `agent_runtime/workflow/validation/contexts.py` defines frozen compact
  performance, risk, and robustness prompt payloads. Each keeps the shared
  experiment summary and relevant scalar metrics, while replacing long return,
  drawdown, and derived-series payloads with canonical paths, row counts,
  periods, extrema, and bounded previews.
- `agent_runtime/workflow/validation/references.py` exposes an explicit core
  evidence allowlist and registers only derived paths actually appended to the
  completed experiment. It validates tool and investigator-report references
  against the target experiment and the investigator's domain; unknown,
  cross-domain, and cross-experiment references fail deterministically.
- `agent_runtime/workflow/validation/team.py` binds one
  `ValidationTeamContext` to each job. The Experiment Planner alone receives
  the experiment tool; each investigator receives only its three narrow domain
  tools after a completed result exists. The performance, risk, and robustness
  reviews execute concurrently, and each report gets its own one-repair typed
  response budget.
- `ValidationVerdict` and the interim `ValidationReviewResult` are strict,
  frozen contracts. Verdict synthesis receives investigator reports and allowed
  evidence paths only, and validates both conclusion IDs and evidence paths
  against the completed experiment.
- `agent_runtime/workflow/validation/report.py` resolves only validated,
  canonical evidence paths into frozen JSON-safe views using the fixed
  evidence-to-view mapping. It renders each cited path once, retains the exact
  citing conclusion IDs and experiment ID, and does not calculate or rewrite
  evidence, conclusion text, or verdict text.
- `ValidationRunResult` combines the complete experiment, investigator
  reports, verdict, and compiled report. The versioned `JobResultEnvelope`
  carries either that payload or the legacy analyst text result.
- `run_workflow` routes by `workflow_kind`; the worker serializes its envelope
  as JSON before base64 transport, the sandbox validates it on decode, and
  `JobRecord` persists the typed result for API retrieval.

Still deliberately absent:

- workflow-image networking and end-to-end Yahoo Finance verification.

**Latest live verification attempt (2026-08-27):** the stateful custom-tool
boundary now survives Antigravity configuration copying and emits the planner's
explicit JSON Schema. A real sandbox job reached the Experiment Planner and
began constructing its frozen specification, but Gemini returned HTTP 429 for
the configured free-tier request quota before the planner could call the tool.
Live workflow verification therefore remains pending available model quota; the
remaining failure is external to the workflow image and validation contracts.

Verification completed after Phase 7:

- `pytest -q agent_runtime/tests` — 117 passed (one pre-existing third-party
  Pydantic deprecation warning);
- `pre-commit run --files` over the Phase 7 Python files — passed.

## Outcome

The completed work should let `agent_runtime` accept a frozen, testable
hypothesis and return one self-contained, typed `ValidationRunResult`:

```text
Frozen Hypothesis
    -> Experiment Planner
    -> Frozen ExperimentSpec
    -> Deterministic baseline, benchmark, and preregistered variants
    -> Canonical ValidationEvidence
    -> Performance, Risk, and Robustness Investigators
    -> Evidence-referenced ValidationVerdict
    -> Deterministically compiled validation report
```

The implementation must preserve the boundary that agents reason while normal
Python code validates inputs, executes experiments, calculates evidence,
validates evidence references, and selects report views.

## Scope

This plan includes:

- migrating and hardening a deterministic backtest engine into
  `agent_runtime`;
- acquiring and normalizing explicitly dated market data through `yfinance`;
- defining frozen experiment and validation-evidence contracts;
- executing the baseline, benchmark, and preregistered robustness variants;
- adding the Experiment Planner and three investigator subagents;
- adding job-local, constrained deterministic calculation tools;
- producing a typed verdict and compiled report;
- serializing the complete result through the runtime job boundary; and
- testing the workflow in the per-job Docker image.

This plan does not include:

- implementing the unfinished Research Team;
- adding a durable evidence database or generic artifact registry;
- building a production-grade market-data service;
- implementing arbitrary model-generated analysis code;
- letting investigators create strategy variants after seeing results;
- letting agents create chart specifications; or
- completing frontend rendering beyond defining the report payload contract.

Until the Research Team is implemented, a validation job should accept a
typed frozen hypothesis directly. This keeps the Validation Team independently
executable and testable.

## Recommended Decisions

The implementation should use the following defaults unless the project owner
explicitly chooses another direction.

### Build inside `agent_runtime`

`agent_runtime` is the current project. Treat `alpha_agents` as reference code,
a regression oracle, and a source of selected calculation primitives. Do not
make the new runtime import `alpha_agents` at execution time.

Keeping the packages independent avoids shipping the previous chat agent,
session store, API contracts, and report machinery inside every workflow
container.

### Port selected code; do not move the old package wholesale

The old backtest folder is not self-contained. Its engine imports both
`alpha_agents.data.query.DataQueryWrapper` and the shared
`alpha_agents.sandbox` module. The old post-backtest pipeline also uses an
untyped, session-scoped `AnalysisStore` that conflicts with the new typed
evidence model.

Port the useful algorithms and tests into new runtime-owned modules. Keep the
old implementation intact until migration parity and the intentional behavior
changes are covered by tests.

### Use a parameterized strategy execution contract

The previous contract is:

```python
generate_signals(data)
```

The recommended validation contract is:

```python
generate_signals(data, parameters)
```

The exact source code, parameters, and source-code hash are frozen in the
`ExperimentSpec` before execution. This lets the experiment runner execute
preregistered parameter variants without asking an agent to rewrite strategy
code after observing the baseline.

The implementation may temporarily support a compatibility adapter for old
one-argument functions, but new validation hypotheses should use the
parameterized contract.

### Fetch explicitly dated data from Yahoo Finance once per experiment

The Experiment Planner must put an explicit test start date, test end date,
date-selection rationale, daily interval, universe, benchmark, and
data-semantic adjustment settings in the frozen `ExperimentSpec`. The upstream
Research Team supplies the frozen hypothesis but does not select validation
dates. The Experiment Planner owns the window: it chooses the dates from the
hypothesis horizon and experiment requirements, explains the choice, and
freezes it before data acquisition or result observation. It must not use
implicit requests such as `period="max"`, "latest available," or an omitted
end date.

`run_validation_experiment` should make one `yfinance` acquisition for the
union of the strategy universe and benchmark, normalize the response, validate
coverage, and freeze it as the job-local `MarketDataSnapshot` before any
baseline or variant is executed. Every baseline, benchmark, parameter, cost,
delay, subperiod run, and internal execution retry must reuse that exact
in-memory snapshot rather than downloading data again.

The final result records the exact request, retrieval time, installed
`yfinance` version, normalized coverage, warnings, and a deterministic hash of
the normalized bars. This detects later provider revisions, but it does not
make a future re-download byte-for-byte reproducible. Durable raw-bar snapshots
are a possible later addition if exact historical replay becomes a product
requirement.

### Put deterministic state guards around agent orchestration

Prompts should instruct the Validation Orchestrator to follow the intended
sequence, but prompts are not the enforcement boundary. `ValidationRunContext`
must reject:

- investigator calculations before experiment completion;
- any backtest request not owned by the Experiment Planner;
- any result with a mismatched `experiment_id` or `spec_hash`;
- modification of frozen core evidence;
- creation of an unplanned robustness variant;
- unknown or disallowed evidence references; and
- duplicate derived calculations that should reuse a prior result.

### Return a typed result envelope, not only narrative text

The current job and workflow-runner boundary is string-only. Validation needs a
versioned JSON result envelope capable of carrying `ValidationRunResult` while
remaining backward-compatible with existing analyst text jobs.

## Repository Reading Order

An implementing agent should read these files in order.

### 1. Product and target behavior

1. [Target research architecture](README.md) — full organization, artifact
   boundaries, and architectural principles.
2. [Validation Team design](validation-team.md) — authoritative team flow,
   evidence contracts, tools, retries, verdict, and report behavior.
3. [Research Team design](research-team.md) — upstream hypothesis handoff and
   currently proposed hypothesis fields.

### 2. Current runtime

1. [Agent runtime overview](../agent-runtime.md) — current execution model and
   operational boundary.
2. [`agent_runtime/workflow/team.py`](../../agent_runtime/workflow/team.py) —
   current Analyst Team plus empty Research and Validation registries.
3. [`agent_runtime/workflow/agents.py`](../../agent_runtime/workflow/agents.py) —
   `SubagentSpec`, custom tools, team configuration, and the Antigravity agent
   lifecycle.
4. [`agent_runtime/workflow/prompts.py`](../../agent_runtime/workflow/prompts.py)
   — existing orchestration prompts and Validation Team placeholder.
5. [`agent_runtime/workflow/base.py`](../../agent_runtime/workflow/base.py) —
   in-container workflow entrypoint; currently invokes only the Analyst Team.
6. [`agent_runtime/models.py`](../../agent_runtime/models.py) — string-oriented
   job contract that must gain a typed result boundary.
7. [`agent_runtime/workflow_runner.py`](../../agent_runtime/workflow_runner.py)
   and [`agent_runtime/sandbox_runner.py`](../../agent_runtime/sandbox_runner.py)
   — base64 string transport into and out of the per-job container.
8. [`agent_runtime/inngest_function/agent_workflow.py`](../../agent_runtime/inngest_function/agent_workflow.py)
   — durable job state changes and outer workflow failure behavior.
9. [`agent_runtime/workflow/market_tools.py`](../../agent_runtime/workflow/market_tools.py)
   — current runtime patterns for `yfinance` calls, normalization, error
   handling, and in-process caching.
10. [`Dockerfile.workflow`](../../Dockerfile.workflow) and
   [`docker-compose.yml`](../../docker-compose.yml) — what is actually available
   inside a workflow container and whether it has outbound network access.
11. Runtime tests under [`agent_runtime/tests/`](../../agent_runtime/tests/) —
    established mocking and contract-testing patterns.

### 3. Previous backtest and analysis implementation

1. [Previous backend README](../../alpha_agents/README.md) — package-level
   overview and execution flows.
2. [As-built backtest documentation](../backend/backtesting.md) — behavior,
   metric definitions, safety boundary, and known limitations.
3. [`alpha_agents/backtest/models.py`](../../alpha_agents/backtest/models.py) —
   previous typed configuration and result models.
4. [`alpha_agents/backtest/engine.py`](../../alpha_agents/backtest/engine.py) —
   simulation order, fills, positions, and result construction.
5. [`alpha_agents/backtest/utils.py`](../../alpha_agents/backtest/utils.py) —
   price helpers, sizing, drawdown, and metrics.
6. [`alpha_agents/backtest/sandbox.py`](../../alpha_agents/backtest/sandbox.py)
   and [`alpha_agents/sandbox.py`](../../alpha_agents/sandbox.py) — generated
   strategy validation and restricted execution.
7. [`alpha_agents/data/query.py`](../../alpha_agents/data/query.py) — old
   DuckDB/Parquet coupling to remove rather than port.
8. [As-built post-backtest analysis documentation](../backend/analysis.md) —
   deterministic diagnostics and their limitations.
9. [`alpha_agents/analysis/executors.py`](../../alpha_agents/analysis/executors.py)
   — reusable calculation ideas mixed with old store and chart responsibilities.
10. [`alpha_agents/analysis/store.py`](../../alpha_agents/analysis/store.py) and
    [`alpha_agents/analysis/models.py`](../../alpha_agents/analysis/models.py) —
    useful reference for prior traceability, but not a storage model to port.
11. Backtest and analysis tests under
    [`alpha_agents/tests/`](../../alpha_agents/tests/), especially
    `test_backtest_engine.py`, `test_backtest_utils.py`, and
    `test_analysis_executors.py`.

## Current-State Gap Analysis

| Required capability | Current state | Required change |
| --- | --- | --- |
| Frozen hypothesis input | Research Team is not implemented; validation accepts plain text | Add a typed validation request containing `FrozenHypothesis` |
| Validation subagents | `VALIDATION_SUBAGENTS` is empty | Build four job-bound `SubagentSpec` entries |
| Experiment tool | No runtime backtest tool | Implement planner-owned `run_validation_experiment` |
| Backtest engine | Exists only in `alpha_agents`, coupled to old data and sandbox modules | Port and harden under `agent_runtime/backtest` |
| Benchmark | Missing from old engine | Add a deterministic benchmark run |
| Parameter variants | Old generated strategy has no parameter argument | Freeze parameterized code and variant values |
| Cost/delay variants | Old analysis approximates costs and time stability after the fact | Rerun the actual engine for every preregistered variant |
| Market data request | The validation placeholder has no date or provider contract | Require the planner to freeze explicit dates and all data-semantic `yfinance` settings |
| Job-local data consistency | Direct API calls can return revised or partially different data | Download once, normalize, hash, validate, and reuse one `MarketDataSnapshot` |
| Typed evidence | Old analysis uses DataFrames, dictionaries, and generic artifacts | Add explicit Pydantic evidence models |
| Job-local derived analyses | No Validation Team context | Add append-only `ValidationRunContext` |
| Investigator context separation | No validation workflow | Add compact typed context builders |
| Evidence-referenced reports | Old claims use table/chart refs, not canonical field paths | Validate exact `ValidationEvidence` paths |
| Deterministic report views | Old executors and chart agent create chart dictionaries | Add fixed evidence-to-view mapping |
| Structured job result | `JobRecord.result` and sandbox transport are strings | Add a versioned typed result envelope |
| Workflow routing | `run_team()` invokes only the Analyst Team | Add an explicit workflow kind and validation route |
| Workflow network | The job container must reach Yahoo Finance | Verify outbound HTTPS and return structured acquisition failures |

## Target Module Layout

Use a generic runtime-owned backtest package and a validation-specific workflow
package:

```text
agent_runtime/
    backtest/
        __init__.py
        models.py
        data.py
        sandbox.py
        engine.py
        metrics.py

    workflow/
        validation/
            __init__.py
            models.py
            calculations.py
            experiment.py
            context.py
            contexts.py
            tools.py
            prompts.py
            team.py
            report.py
```

The split is intentional:

- `agent_runtime/backtest` knows how to load typed bars, execute a frozen
  strategy, simulate a portfolio, and return typed numerical results.
- `agent_runtime/workflow/validation` knows about hypotheses, experiment IDs,
  evidence paths, investigator roles, verdicts, and report views.
- Neither the backtest engine nor calculation functions know about prompts,
  charts, job stores, or agent conversations.

If the implementation remains small, `context.py` and `contexts.py` may be
combined. Do not combine numerical calculations with agent tool wrappers.

## Core Contracts

The exact field names should be finalized in the first implementation change.
The following shapes define the required responsibilities.

### Frozen hypothesis

The Validation Team cannot depend on the original conversation. The input must
contain enough information to determine whether an experiment is feasible:

```python
FrozenHypothesis:
    hypothesis_id: str
    hypothesis_version: int
    thesis: str
    rationale: str
    universe: list[str]
    signal_description: str
    entry_rule: str
    exit_rule: str
    holding_period: str | None
    parameters: dict[str, ScalarParameter]
    benchmark: str
    supporting_evidence: list[str]
```

Do not silently infer a missing benchmark, universe, entry rule, exit rule, or
material parameter. Return a structured feasibility issue to the caller.

### Experiment specification

The Experiment Planner turns the hypothesis into an executable plan before any
result is observed:

```python
ExperimentSpec:
    experiment_id: str
    hypothesis_id: str
    hypothesis_version: int
    universe: tuple[str, ...]
    benchmark: str
    market_data: MarketDataRequest
    strategy_code: str
    strategy_code_hash: str
    baseline_parameters: dict[str, ScalarParameter]
    parameter_variants: tuple[ParameterVariantSpec, ...]
    transaction_cost_variants: tuple[CostVariantSpec, ...]
    execution_delay_variants: tuple[DelayVariantSpec, ...]
    subperiods: tuple[SubperiodSpec, ...]
    portfolio: PortfolioSpec
    engine_version: str

MarketDataRequest:
    provider: Literal["yfinance"]
    test_start_date: date
    test_end_date: date
    date_selection_rationale: str
    warmup_trading_days: int
    interval: Literal["1d"]
    auto_adjust: bool
    actions: bool
    repair: bool
    prepost: bool
```

Use immutable tuples or frozen nested models for all verdict-affecting fields.
Generate `spec_hash` from canonical JSON with sorted keys and explicit `null`
handling. The hash must include the code, exact market-data request, engine
version, and all variants.

Use inclusive `test_start_date` and `test_end_date` semantics in the domain
model. The yfinance adapter owns conversion to the installed API's exclusive
`end` argument. Fetch enough earlier data for the declared warmup, but do not
allow orders or reported test returns before `test_start_date`.

Set every yfinance option explicitly rather than relying on library defaults.
The recommended first daily-bar request uses `interval="1d"`,
`auto_adjust=True`, `actions=False`, `repair=False`, `prepost=False`,
`threads=False`, and `progress=False`. Normalize adjusted OHLC consistently;
when `auto_adjust=True`, the normalized adjusted-close field is the returned
adjusted `Close`.

Only data-semantic choices belong to the planner-owned specification. Adapter
operations such as `threads=False`, `progress=False`, and the request timeout
are fixed in code or runtime configuration and recorded as acquisition
provenance; they are not tunable research parameters.

### Job-local market-data snapshot

Data acquisition is part of deterministic experiment setup, but Yahoo Finance
is an external mutable source. Isolate that mutability behind a frozen snapshot:

```python
MarketDataSnapshot:
    request: MarketDataRequest
    provider: Literal["yfinance"]
    provider_library_version: str
    fetched_at: datetime
    data_hash: str
    bars: tuple[MarketBar, ...]
    coverage: tuple[SymbolCoverage, ...]
    warnings: tuple[str, ...]
```

Hash canonical normalized bars after sorting by symbol and date. Normalize the
multi-index yfinance response into explicit `symbol`, `date`, `open`, `high`,
`low`, `close`, `adj_close`, and `volume` fields; remove duplicate symbol/date
rows; and use one documented timezone/date convention.

The snapshot stays in workflow memory and is shared by every completed run.
The final `ValidationExperimentResult` may serialize snapshot metadata and its
hash without serializing all input bars, because completed raw run results are
already retained. If exact future replay is required, persisting the raw bars
must be designed separately rather than silently re-downloading them.

### Backtest result

The migrated engine should continue returning an engine-owned result rather
than `ValidationEvidence`:

```python
BacktestResult:
    run_id: str
    run_kind: baseline | benchmark | parameter | cost | delay | subperiod
    config: FrozenBacktestConfig
    equity_curve: tuple[EquityPoint, ...]
    drawdown_series: tuple[DrawdownPoint, ...]
    daily_returns: tuple[ReturnPoint, ...]
    trades: tuple[Trade, ...]
    metrics: BacktestMetrics
    warnings: tuple[str, ...]
```

Keeping this contract independent lets the engine be tested without agents or
evidence-path rules.

### Validation evidence and result

Follow the authoritative fields in the Validation Team design. The experiment
adapter maps completed backtests into:

```python
ValidationExperimentResult:
    experiment_id: str
    hypothesis_id: str
    frozen_spec: ExperimentSpec
    spec_hash: str
    data_snapshot: MarketDataSnapshotMetadata
    completed_runs: CompletedRuns
    evidence: ValidationEvidence
    warnings: tuple[str, ...]
    attempt_history: tuple[ExperimentAttempt, ...]

ValidationEvidence:
    experiment: ExperimentSummary
    performance: PerformanceEvidence
    risk: RiskEvidence
    robustness: RobustnessEvidence
```

Core evidence is immutable after experiment completion. Derived evidence must
be added only through `ValidationRunContext` append methods.

### Investigator reports and verdict

Agent outputs must be parsed and validated as typed models:

```python
InvestigatorReport:
    investigator: performance | risk | robustness
    conclusions: tuple[InvestigatorConclusion, ...]
    limitations: tuple[str, ...]

InvestigatorConclusion:
    conclusion_id: str
    text: str
    evidence_refs: tuple[str, ...]

ValidationVerdict:
    outcome: SUPPORTED | MIXED | NOT_SUPPORTED | INSUFFICIENT_EVIDENCE
    reasoning: str
    conclusion_refs: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    limitations: tuple[str, ...]
```

Each investigator should return two to four conclusions. A material conclusion
without an allowed evidence path is invalid.

### Job result envelope

Use a versioned discriminated result rather than changing every result into an
untyped dictionary:

```python
JobResultEnvelope:
    schema_version: Literal["1"]
    kind: analyst_text | validation_run
    payload: AnalystTextResult | ValidationRunResult
```

The worker should JSON-serialize the envelope before base64 transport. The
runtime API and Redis job store should round-trip the Pydantic model without
discarding the full evidence.

## Experiment and Evidence Invariants

These rules are implementation requirements, not only prompt instructions.

1. The hypothesis is read-only during planning and execution.
2. A specification is validated before it becomes frozen.
3. `experiment_id` and `spec_hash` identify exactly one frozen experiment.
4. The planner freezes explicit test dates and yfinance request settings before
   data acquisition.
5. One normalized `MarketDataSnapshot` is acquired and frozen before the first
   run.
6. An execution retry reuses the same specification and data snapshot
   byte-for-byte.
7. Baseline, benchmark, and every verdict-affecting variant are declared before
   the baseline result is visible to an investigator.
8. Investigators never call the backtest engine or `yfinance`.
9. Robustness tools compare completed runs; they never create a run.
10. Core evidence cannot be modified after experiment completion.
11. Derived evidence is append-only and deterministically identified by its
   calculation name, parameters, source paths, and experiment hash.
12. Identical derived calculation calls return the prior `analysis_id`.
13. Investigator prompts contain compact previews rather than complete daily
    series.
14. Every verdict-affecting conclusion cites allowed evidence paths.
15. The report compiler presents existing evidence and cannot add calculations
    or influence the verdict.
16. A failed or incomplete experiment produces `INSUFFICIENT_EVIDENCE` and
    skips the investigators.

The date window is intentionally absent from `FrozenHypothesis`: choosing it is
a responsibility of the Experiment Planner. This is not considered inventing a
missing hypothesis detail, but the choice must occur before market data or
backtest output is observed and must be recorded in the frozen specification.

## Reuse Matrix

| Previous code | Recommendation | Required adaptation |
| --- | --- | --- |
| `backtest/models.py` | Port | Freeze configs, add run kinds, daily returns, warnings, stronger validation |
| `backtest/engine.py` | Port algorithmic structure | Accept normalized bars or a snapshot, correct accounting, add benchmark and variant-friendly execution |
| `backtest/utils.py` price helpers | Port selectively | Normalize date types and handle symbol-specific next trading dates |
| `backtest/utils.py` drawdown and metrics | Refactor | Start from declared initial capital, centralize units, add volatility/downside/worst-day metrics |
| `backtest/sandbox.py` | Port and harden | Accept parameters, validate signature, add time/resource and look-ahead safeguards |
| shared `alpha_agents/sandbox.py` | Port minimal primitives | Keep runtime package independent and narrow the allowed namespace |
| `backtest/codegen.py` | Do not port directly | Replace LangChain-specific generation with Experiment Planner output plus deterministic validation |
| `data/query.py` | Do not port | Replace the DuckDB/Parquet path with a runtime-owned `YFinanceDataProvider` |
| `workflow/market_tools.py` | Reuse runtime patterns | Share normalization/error ideas, but use a validation-specific snapshot contract and explicit dates |
| performance attribution executor | Reuse calculation idea | Return typed analysis; do not sum percentage PnL as dollar attribution |
| drawdown executor | Reuse calculation idea | Return typed episodes; define recovery/end semantics explicitly |
| transaction-cost executor | Do not reuse as robustness evidence | Run actual cost variants through the engine |
| robustness executor | Reuse rolling/subperiod math only | Use preregistered, independently completed runs |
| `AnalysisStore` | Do not port | Replace with typed job-local `ValidationRunContext` |
| old chart dictionaries | Do not port | Use fixed evidence-to-view mappings in report compiler |
| old analysis LLM pipeline | Do not port | Use the three specialist investigators and deterministic compiler |

## Backtest Hardening Requirements

Passing the previous tests establishes a useful baseline but does not establish
validation-grade financial correctness. Add tests and fixes for the following
before using the engine to support a research verdict.

### Accounting and metrics

- Include the declared initial capital as the return baseline.
- Ensure final forced liquidation and all final fees affect final equity.
- Verify cash, long market value, short liability, and total equity invariants
  on every simulated date.
- Verify short entry, cover, and fee accounting with hand-calculated examples.
- Distinguish percent fields from decimal-return fields in names and models.
- Decide and document whether volatility uses sample or population standard
  deviation.
- Use one annualization convention across baseline, benchmark, variants, and
  derived calculations.
- Represent an infinite profit factor safely in JSON.
- Define no-trade and zero-volatility behavior explicitly.

### Execution semantics

- Require the Experiment Planner to specify the test start and end dates; do
  not accept an implicit yfinance period.
- Validate that the end date is after the start date, not in the future, and
  does not knowingly include an incomplete current daily bar.
- Separate warmup bars from the reported and tradable test window.
- Use the next trading date for each symbol rather than only the next date in a
  global union when calculating `next_day_open` fills.
- Prohibit or label same-day-close execution when a signal uses that close.
- Freeze the signal timestamp and fill timestamp assumptions in the spec.
- Validate positive capital, fee bounds, date ordering, unique non-empty
  universes, supported sizing, and feasible benchmarks.
- Decide how missing bars, delisted symbols, and unavailable benchmark dates
  affect the run and record deterministic warnings.

### Generated-strategy safety

- Require exactly one supported `generate_signals` function signature.
- Continue rejecting imports and dangerous builtins.
- Limit the execution namespace to pandas, NumPy, safe builtins, the input
  frame, and frozen parameters.
- Reject obvious future-looking expressions such as negative shifts and
  centered rolling windows.
- Add prefix-invariance tests: a signal for date `t` should not change when
  rows after `t` are removed.
- Apply execution time and memory limits. The outer Docker sandbox is valuable,
  but do not rely on it as the only strategy-code guardrail.

### Known limitations to retain as explicit evidence warnings

Unless implemented as part of the migration, report the absence of:

- slippage and market impact;
- borrow availability and borrow costs;
- dividends and corporate-action modeling;
- liquidity and volume constraints;
- leverage and margin rules; and
- survivorship-bias controls for a present-day universe.

These warnings belong in `ExperimentSummary` and the final report limitations,
not only in developer documentation.

## Phased Implementation

Each phase should be independently reviewable. Do not start by wiring all four
agents to placeholder or untyped tools.

### Phase 0 — Contract fixtures and execution spike

**Goal:** remove ambiguity before porting the engine.

**Status: complete (2026-08-27).** The work and acceptance criteria below are
implemented and covered by the fixtures and tests listed in the implementation
status above. The response-retry seam is intentionally generic and will be
bound to individual investigator configs in Phase 5.

Work:

1. Create one complete frozen hypothesis fixture with an explicit universe,
   benchmark, parameterized rules, and planned variants.
2. Write the expected canonical `ExperimentSpec` fixture, including the
   planner-selected dates and date-selection rationale.
3. Confirm that an Antigravity subagent custom tool can receive a Pydantic-like
   JSON object and return a JSON-serializable typed result.
4. Confirm how individual subagent final responses will be captured, parsed,
   and retried as `InvestigatorReport` models.
5. Decide the workflow selector field on `JobSpec` while preserving current
   analyst jobs.

Files:

- new `agent_runtime/workflow/validation/models.py`;
- new validation model tests;
- small additions to `agent_runtime/models.py` only if needed for the spike.

Acceptance criteria:

- the frozen hypothesis and specification round-trip through JSON;
- the same specification always has the same `spec_hash`;
- an unknown or missing material field fails with a structured validation
  error; and
- no external data or model call is required for model unit tests.

### Phase 1 — Runtime-owned backtest package

**Goal:** reproduce the useful old-engine behavior without an `alpha_agents`
runtime dependency.

**Status: complete (2026-08-27).** The runtime-owned package and its tests are
implemented. It intentionally supports equal-weight sizing in engine version
1; inverse-volatility remains an explicit unsupported execution mode rather
than silently changing a frozen portfolio assumption.

Work:

1. Create `agent_runtime/backtest` modules.
2. Port models, sandbox primitives, simulation structure, and metric helpers.
3. Introduce `HistoricalDataProvider` and `YFinanceDataProvider`.
4. Add the parameterized signal function contract.
5. Add explicit `MarketDataRequest`, normalized `MarketDataSnapshot`, data
   hashing, and engine version identifiers.
6. Port old unit tests first, then add hardening tests.
7. Add intentional behavior-change tests for corrected accounting.

Files to reference:

- `alpha_agents/backtest/models.py`;
- `alpha_agents/backtest/engine.py`;
- `alpha_agents/backtest/utils.py`;
- `alpha_agents/backtest/sandbox.py`;
- `alpha_agents/sandbox.py`;
- `alpha_agents/data/query.py` only to identify old coupling to remove;
- `agent_runtime/workflow/market_tools.py` for current yfinance patterns;
- related `alpha_agents/tests/test_backtest_*.py`.

Acceptance criteria:

- `agent_runtime/backtest` imports nothing from `alpha_agents`;
- a synthetic in-memory provider can run a deterministic unit-test backtest;
- a mocked yfinance response normalizes into stable bars and a stable
  `data_hash`;
- the adapter makes one acquisition for universe plus benchmark and applies
  the frozen date window and options;
- all accounting and look-ahead hardening tests pass; and
- the old engine remains untouched during the parity phase.

### Phase 2 — Experiment runner and core evidence

**Goal:** implement the deterministic center of the Validation Team before
adding investigators.

**Status: complete (2026-08-27).** The runner and its core evidence contracts
are implemented in `agent_runtime/workflow/validation/experiment.py` and
`models.py`. The backtest engine accepts a snapshot containing the union of
strategy and benchmark symbols and a compatible frozen subperiod window, so no
variant causes a second data download. Offline tests cover the full run set,
idempotency, retry reuse, and structured incomplete results.

Work:

1. Implement `validate_experiment_spec` and canonical hashing.
2. Implement `run_validation_experiment` as a planner-owned adapter.
3. Download, normalize, validate, hash, and freeze one job-local yfinance
   snapshot for the universe and benchmark.
4. Execute baseline and buy-and-hold benchmark from that snapshot.
5. Execute each preregistered parameter, cost, and delay variant as a real
   engine run.
6. Execute fixed subperiod specifications from the same snapshot.
7. Map completed results into mandatory performance, risk, and robustness
   evidence.
8. Record request provenance, data coverage, data hash, warnings, and every
   acquisition/execution attempt.
9. Add job-local idempotency for `(experiment_id, spec_hash)`.

Files:

- `agent_runtime/workflow/validation/experiment.py`;
- `agent_runtime/workflow/validation/models.py`;
- experiment and evidence tests.

Acceptance criteria:

- all completed runs came from the frozen specification;
- all completed runs used the same `data_hash`;
- the benchmark and variants contain independently calculated metrics;
- a repeated request reuses the completed result;
- a mismatched hash for an existing experiment ID is rejected;
- transient execution retries keep the exact hash; and
- exhausted execution retries return structured insufficient evidence rather
  than partial core evidence.

### Phase 3 — Pure calculations and job-local context

**Status: complete (2026-08-27).** All nine pure calculations, append-only
`ValidationRunContext`, deterministic derived IDs, and constrained tool
wrappers are implemented in `calculations.py`, `context.py`, and `tools.py`.
Offline tests cover calculation semantics, the immutable-core boundary,
identity reuse, unknown/incomplete experiment rejection, and every wrapper's
parameter restrictions.

**Goal:** support safe investigator follow-up without exposing raw calculation
or execution capabilities.

Work:

1. Extract pure typed calculations from the old analysis executors.
2. Implement `ValidationRunContext` with immutable core evidence and
   append-only derived analysis collections.
3. Implement deterministic derived `analysis_id` generation and reuse.
4. Start with one calculation wrapper per investigator:
   - `calculate_rolling_performance`;
   - `calculate_drawdown_episodes`; and
   - `compare_execution_assumptions`.
5. Add the remaining tools one at a time after the first three are stable.

Files:

- `agent_runtime/workflow/validation/calculations.py`;
- `agent_runtime/workflow/validation/context.py`;
- `agent_runtime/workflow/validation/tools.py`;
- deterministic calculation, context, and wrapper tests.

Acceptance criteria:

- pure calculations do not import agent, prompt, or report modules;
- wrappers accept only `experiment_id` and constrained parameters;
- raw arrays and arbitrary code cannot be supplied through tool parameters;
- identical tool calls return the same `analysis_id` without duplication;
- derived evidence records parameters and source evidence paths; and
- no wrapper can execute a backtest or modify core evidence.

### Phase 4 — Compact contexts and evidence references

**Goal:** establish the exact information boundary for each investigator.

**Status: complete (2026-08-27).** The implementation provides typed compact
contexts, exact core and currently registered-derived evidence paths, and
result-bound investigator-report validation. Contexts omit full equity,
return, and drawdown series in favor of canonical paths and bounded summaries.

Work:

1. Build separate performance, risk, and robustness compact-context builders.
2. Include every relevant scalar metric.
3. Replace long series with exact paths, row counts, periods, extrema, and a
   small preview.
4. Build the core evidence-path allowlist from explicit model paths.
5. Register derived parameterized paths as analyses are appended.
6. Add report validation for conclusion counts, unique IDs, and evidence
   references.

Files:

- `agent_runtime/workflow/validation/contexts.py`;
- evidence-reference helpers in `models.py` or a small internal helper module;
- context and report-validation tests.

Acceptance criteria:

- investigator prompts never contain full equity, return, or drawdown series;
- every compact series summary retains its canonical path;
- performance context excludes risk- and robustness-only details, and likewise
  for the other roles;
- allowed core and derived references validate; and
- an unknown or cross-experiment reference fails deterministically.

### Phase 5 — Validation agents and bounded retries

**Goal:** populate the Validation Team with real, job-bound subagents.

**Status: complete (2026-08-27).** `ValidationTeamContext` enforces the
planner-to-investigator transition and owns the append-only result view.
Validation agents have no built-in tools, planner execution is bound only to
the Experiment Planner, investigator reviews run concurrently with independent
repair budgets, and typed verdict validation accepts only returned conclusion
IDs and evidence paths from the completed experiment.

Work:

1. Add instructions for the Experiment Planner and all three investigators.
2. Replace the static empty validation list with
   `build_validation_subagents(context)`.
3. Bind `run_validation_experiment` only to the Experiment Planner.
4. Bind only domain-appropriate calculation tools to each investigator.
5. Disable all built-in tools for validation subagents.
6. Enforce planner-before-investigator state transitions in Python.
7. Run the three investigator reviews concurrently after experiment
   completion.
8. Parse each response as `InvestigatorReport` and retry an invalid report once.
9. Have the Validation Orchestrator synthesize a typed verdict using only the
   completed reports and their evidence paths.

Files:

- `agent_runtime/workflow/validation/prompts.py`;
- `agent_runtime/workflow/validation/team.py`;
- changes to `agent_runtime/workflow/team.py` and possibly
  `agent_runtime/workflow/agents.py` for generic typed responses;
- agent configuration, orchestration, retry, and capability tests.

Acceptance criteria:

- the Experiment Planner is the only component capable of backtest execution;
- investigators start only after a complete experiment exists;
- every investigator receives only its compact domain context;
- one investigator failure or invalid output uses only its own retry budget;
- an investigator calculation failure does not rerun the experiment;
- the verdict references investigator conclusions and valid evidence; and
- an incomplete experiment skips all investigators and returns
  `INSUFFICIENT_EVIDENCE`.

### Phase 6 — Deterministic report compiler

**Goal:** turn evidence-referenced conclusions into a renderable report without
another reasoning step.

**Status: complete (2026-08-27).** `report.py` validates the completed review,
resolves only registered evidence references, and maps each one to a fixed
metric-card, line-chart, bar-chart, area-chart, or table payload. It
deduplicates references while preserving all citing conclusion IDs and handles
structured insufficient-evidence reviews with no evidence views.

Work:

1. Implement the fixed evidence-prefix-to-view mapping from the target design.
2. Resolve values and series from canonical evidence paths.
3. Render every unique evidence reference cited by investigator conclusions.
4. Deduplicate repeated references while retaining every citing conclusion ID.
5. Retain conclusion, evidence, and experiment identifiers on every view.
6. Assemble the complete `CompiledValidationReport`.

Files:

- `agent_runtime/workflow/validation/report.py`;
- report compiler and evidence-resolution tests.

Acceptance criteria:

- unknown paths fail compilation rather than being silently omitted;
- the compiler performs no financial calculation;
- the compiler cannot change conclusion or verdict text;
- output views are deterministic for the same result; and
- every cited evidence reference is rendered once with links to its citing
  conclusions.

### Phase 7 — Runtime routing and result serialization

**Goal:** execute the validation workflow through the real job system.

**Status: complete (2026-08-27).** `ValidationJobRequest` makes the frozen
hypothesis explicit at submission; `run_workflow` routes it to the validation
pipeline and returns a versioned `JobResultEnvelope`. The worker and sandbox
round-trip JSON-safe envelopes over the existing base64 channel, and `JobRecord`
now persists the typed payload for API retrieval.

Work:

1. Add an explicit workflow kind to the job request contract.
2. Add the typed frozen-hypothesis validation request.
3. Route analyst jobs to the current Analyst Team and validation jobs to the
   new Validation Team.
4. Change `run_workflow` to return `JobResultEnvelope`.
5. JSON-serialize and base64-encode the envelope in `workflow_runner.py`.
6. Decode and validate it in `sandbox_runner.py`.
7. Store the typed result in `JobRecord` and return it from the API.
8. Keep existing analyst jobs and their tests backward-compatible.

Files:

- `agent_runtime/models.py`;
- `agent_runtime/workflow/base.py`;
- `agent_runtime/workflow_runner.py`;
- `agent_runtime/sandbox_runner.py`;
- `agent_runtime/inngest_function/agent_workflow.py`;
- job submission API schemas and routes;
- runtime API, store, runner, and sandbox tests.

Acceptance criteria:

- current analyst jobs still submit, execute, and deserialize correctly;
- validation jobs round-trip the full canonical evidence through the worker and
  job store;
- failed decoding or schema validation marks the job failed with a useful
  error; and
- the job result includes a schema version suitable for future migrations.

### Phase 8 — Workflow networking and end-to-end validation

**Goal:** prove that the feature works in the environment that actually runs
jobs.

**Status: implementation complete; live environment verification pending
(2026-08-27).** `Dockerfile.workflow` is configured to build from the frozen
lockfile and verify the pinned `yfinance` import. The dedicated workflow bridge
network remains outbound-capable for Yahoo HTTPS while Redis and Inngest are not
attached; the sandbox forwards only the trace collector and explicit Yahoo
timeout/acquisition-attempt controls. Workflow-stage traces cover planning,
acquisition (including its `data_hash`), execution, all three investigators,
verdict synthesis, and report completion. Normal tests mock the provider, while
`RUN_VALIDATION_NETWORK_SMOKE=1` enables the fixed-date live Yahoo smoke test.

Work:

1. Confirm the workflow image includes the pinned `yfinance` dependency.
2. Confirm the per-job workflow network permits outbound Yahoo Finance HTTPS
   access without granting Redis access.
3. Add explicit yfinance timeout and acquisition retry configuration.
4. Run one fixed, explicitly dated validation hypothesis through the real
   sandbox runner.
5. Verify request provenance, coverage, and `data_hash` in the result.
6. Verify trace events for planning, acquisition, execution, each investigator,
   verdict, and
   report completion.

Files:

- `Dockerfile.workflow`;
- `agent_runtime/config.py` and constants;
- Compose files if new environment values are required;
- end-to-end sandbox and workflow tests;
- operational documentation.

Acceptance criteria:

- the workflow image contains every required module and yfinance dependency;
- every run and variant within one experiment uses the same downloaded
  `data_hash`;
- the container does not need Redis access;
- transient internal execution retries preserve the frozen specification and
  do not re-download a completed snapshot;
- provider failures and insufficient symbol/date coverage return structured
  insufficient evidence; and
- a complete `ValidationRunResult` is available through the runtime API.

## Retry and Failure Implementation

Keep retry ownership explicit.

| Stage | Owner | Attempts | What may change |
| --- | --- | --- | --- |
| Experiment planning | Validation orchestration | Initial plus two repairs | Invalid plan fields only; never the frozen hypothesis |
| Market-data acquisition | `run_validation_experiment` | Initial plus two transient retries until a snapshot exists | Attempt metadata only; request is frozen |
| Experiment execution | `run_validation_experiment` | Initial plus two transient retries | Attempt metadata only; snapshot is frozen |
| Investigator calculation | Tool wrapper | One transient retry | Attempt metadata only |
| Investigator report | Validation orchestration | Initial plus one repair | Report structure/text; never evidence |
| Report compilation | Deterministic workflow | No model retry | Fix code or return structured failure |

Classify errors rather than retrying everything:

- schema, feasibility, invalid parameter, unknown evidence path, and hash
  mismatch errors are deterministic and should not be execution-retried;
- temporary Yahoo Finance, resource, or timeout failures may be retried within
  the stated budget; once a valid snapshot exists it is never re-downloaded for
  an execution retry; and
- a process-level crash should fail the job unless the frozen spec can be
  recovered exactly.

The current Inngest wrapper catches workflow exceptions and records a failed
job, so its outer retry configuration should not be assumed to implement the
Validation Team retry policy.

## Test Strategy

### Unit tests

- Pydantic constraints and JSON round-trips.
- Canonical hashing and ID generation.
- Metrics against hand-calculated fixtures.
- Long and short accounting invariants.
- Drawdown, tail, rolling, concentration, and subperiod calculations.
- Context compaction and evidence-path validation.
- Deterministic report view selection.

### Property and metamorphic tests

- Equity equals cash plus long value minus short liability.
- Drawdown is never positive and is zero at a new peak.
- Increasing transaction costs cannot improve an otherwise identical run.
- A one-day execution delay uses no earlier fill than the baseline.
- An identical tool invocation creates no additional derived analysis.
- Adding future rows does not change historical signals in prefix-invariance
  fixtures.

### Integration tests

- Backtest engine with an in-memory provider.
- Yfinance provider with committed mocked single- and multi-symbol responses.
- Explicit inclusive test-window and exclusive provider-end conversion.
- Missing ticker, partial coverage, duplicate row, timeout, and retry behavior.
- Baseline plus benchmark and every variant.
- Planner tool bound to one job-local context.
- Three investigator contexts and typed report parsing.
- Invalid report retry without experiment rerun.
- Insufficient-evidence path after exhausted planning or execution.

### Migration tests

- Port the previous backtest utility and engine tests.
- Create golden fixtures comparing old and new results where semantics are
  unchanged.
- Document intentional differences for accounting, fills, metrics, and variant
  execution rather than weakening tests to make them match.

### End-to-end tests

- `JobSpec` submission through the runtime API.
- Inngest execution with `run_in_sandbox` mocked for normal unit coverage.
- Opt-in network smoke test for one small, explicitly dated hypothesis; normal
  test runs must not depend on Yahoo Finance availability.
- JSON result retrieval from the job endpoint.
- Trace stream closes with `done` for both success and failure.

The relevant previous and runtime subset was healthy when this plan was
written: 64 selected tests passed across backtest utilities, the backtest
engine, deterministic analysis executors, and the current runtime team. That is
a migration baseline, not evidence that the old financial semantics are
validation-grade.

## Suggested Change Sequence

Keep changes small enough to review and revert independently:

1. Validation schemas, fixtures, and frozen-spec hashing.
2. Runtime-owned backtest package and yfinance snapshot adapter.
3. Accounting hardening, parameterized signals, benchmark, and parity tests.
4. Experiment runner and core evidence.
5. Pure calculations, `ValidationRunContext`, and one tool per investigator.
6. Compact contexts and evidence-reference validation.
7. Validation subagents, orchestration state guards, and typed verdict.
8. Deterministic report compiler.
9. Typed runtime result transport and workflow routing.
10. Workflow networking, yfinance configuration, and end-to-end tests.

Do not combine the engine migration, four agents, report compiler, and result
transport into one change. Failures would be difficult to localize and the
deterministic core would be impossible to review independently from prompts.

## Definition of Done

The Validation Team MVP is complete when all of the following are true:

- a typed frozen hypothesis can be submitted directly to `agent_runtime`;
- the Experiment Planner produces a valid frozen `ExperimentSpec` or a
  structured feasibility failure;
- the specification contains explicit test dates, selection rationale, and
  data-semantic yfinance request options;
- one normalized, hashed yfinance snapshot is shared by all runs in the
  experiment;
- the experiment runner executes the baseline, benchmark, and all
  preregistered variants deterministically;
- the result includes complete typed performance, risk, and robustness core
  evidence;
- identical experiment and derived-analysis calls are idempotent;
- the three investigators receive compact, role-specific contexts and have no
  general tools or backtest capability;
- all material conclusions contain valid canonical evidence paths;
- the Validation Orchestrator returns one of the four allowed verdicts;
- the deterministic compiler produces traceable views without new
  calculations;
- the complete `ValidationRunResult` survives container transport, job-store
  serialization, and API retrieval;
- current Analyst Team jobs remain functional;
- unit, integration, migration, and workflow-image smoke tests pass; and
- known financial and data limitations appear in the returned evidence and
  report.

## Implementation Guardrails

An implementing agent should not:

- import `alpha_agents` from new runtime code;
- expose the backtest engine as a global conversational tool;
- let the Robustness Investigator create or execute a new variant;
- send full daily series to investigator prompts;
- store evidence only as dictionaries or DataFrames;
- let agents invent evidence references or chart specifications;
- treat the old transaction-cost sensitivity approximation as an executed
  robustness test;
- let any investigator call yfinance or download data again after the job-local
  snapshot is frozen;
- rely only on prompt text for workflow ordering or authorization; or
- add an evidence database before the job-local workflow is working end to end.

## Follow-up Work After the MVP

The following are intentionally deferred:

- Research Team integration and automatic Hypothesis Store handoff;
- a declarative strategy DSL that can replace generated Python;
- durable raw-market-data snapshots for byte-for-byte replay after a workflow
  process has ended;
- portfolio-level dollar attribution and factor attribution;
- slippage, borrow, dividends, corporate actions, liquidity, and survivorship
  modeling;
- multiple-testing corrections and walk-forward validation;
- durable evidence retrieval separate from the job result;
- frontend report rendering and interactive evidence drill-down; and
- exploratory follow-up experiments linked to, but unable to upgrade, the
  original confirmatory verdict.

These additions should preserve the contracts and invariants in this document
rather than reopening the agent/tool boundary.
