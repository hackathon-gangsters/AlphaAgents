# Validation Team

**Status: current implementation.** The Validation Team is implemented under
`agent_runtime/`. This page documents the behavior and boundaries that the code
currently enforces, plus the files and tests to change when extending it.

The team accepts an executable frozen hypothesis, runs one deterministic
competition experiment, asks three constrained investigators to interpret the
completed evidence, produces an evidence-referenced verdict, and compiles a
renderer-ready report payload without adding calculations during rendering.

The implemented [Research Team](research-team.md) can call this pipeline for up
to two discovery-selected family baselines. It freezes the selected configuration as
the baseline, supplies other successfully executed family configurations as
preregistered parameter variants, preserves each complete validation report,
and returns each complete report to the deterministic campaign summary after all
baseline runs.

## Start Here

Read these files in order when changing the workflow:

1. `agent_runtime/workflow/validation/models.py` — frozen input, specification,
   evidence, investigator, and verdict contracts.
2. `agent_runtime/workflow/validation/specification.py` — the standard
   competition policy.
3. `agent_runtime/workflow/validation/experiment.py` — snapshot acquisition,
   backtest execution, retries, and core-evidence construction.
4. `agent_runtime/workflow/validation/team.py` — job-local state, investigator
   capabilities, concurrent reviews, verdict synthesis, and lifecycle traces.
5. `agent_runtime/workflow/validation/references.py` and `report.py` — the
   reportable evidence surface and deterministic evidence-to-view mapping.
6. `agent_runtime/workflow/base.py` and `agent_runtime/models.py` — workflow
   routing and the persisted result envelope.

The narrowest useful regression tests are listed in [Test Map](#test-map).

## Implemented Flow

```mermaid
flowchart TB
    J[ValidationJobRequest<br/>FrozenHypothesis + as_of_date]

    subgraph VT[Validation Team]
        S[[build_standard_experiment_spec]]
        E[[ValidationExperimentRunner.run]]
        VE[(Frozen Spec + ValidationEvidence)]

        P[Performance Investigator]
        R[Risk Investigator]
        B[Robustness Investigator]
        IR[Validated Investigator Reports]
        V[Validation Verdict]
        RC[[compile_validation_report]]

        S --> E --> VE
        VE --> P
        VE --> R
        VE --> B
        P --> IR
        R --> IR
        B --> IR
        IR --> V
        VE --> RC
        IR --> RC
        V --> RC
    end

    O[JobResultEnvelope: validation_run]

    J --> S
    RC --> O
```

The diagram shows the main artifact flow. Inside any investigator, optional
derived analysis follows a smaller local loop:

```text
ValidationEvidence
    -> constrained deterministic calculation
    -> append derived result to ValidationEvidence
    -> return evidence reference + preview to the requesting investigator
    -> cite that reference in the investigator report
```

An exhausted acquisition or execution produces structured insufficient
evidence, skips all three investigators, and continues directly to report
compilation with an `INSUFFICIENT_EVIDENCE` verdict. That failure branch is
described in detail below rather than added to the overview diagram.

`agent_runtime.workflow.base.run_workflow()` is the in-container entrypoint. It
keeps `analyst` as the default workflow kind. A Validation job must set
`workflow_kind="validation"` and carry the matching typed `validation_request`;
`JobSpec` rejects missing or mismatched typed requests. For Validation jobs,
conversational `message`, `history`, and selected skills do not define the
experiment; the input is `ValidationJobRequest.hypothesis` plus its persisted
`as_of_date`.

The specification builder and experiment runner are ordinary Python. Agents do
not select dates, alter a frozen strategy, acquire data, run backtests, create
variants, calculate metrics, or choose chart types.

## Input Contract

`FrozenHypothesis` is the immutable input to every Validation run. Direct
Validation jobs submit it in `ValidationJobRequest`; Research campaigns build
it deterministically from the selected discovery candidate, its original
thesis, and its frozen family. It requires:

- identity and narrative: `hypothesis_id`, `hypothesis_version`, `thesis`, and
  `rationale`;
- executable strategy definition: `strategy_code`, `parameters`,
  `signal_description`, `entry_rule`, `exit_rule`, and optional
  `holding_period`;
- execution constraints: `universe`, `benchmark`, `warmup_trading_days`, and
  `max_positions`; and
- at least one `supporting_evidence` reference.

Strategy source must define this parameterized entrypoint:

```python
def generate_signals(data, parameters):
    ...
```

The Pydantic model is frozen and rejects unknown fields. It validates symbols,
finite scalar parameters, position limits, and the strategy source before a job
can execute. `ExperimentSpec` also stores the strategy-source SHA-256 digest and
derives `spec_hash` from canonical JSON. Contract or serialization changes can
therefore change golden hashes and must be intentional.

`ValidationJobRequest.as_of_date` defaults to the submission date and cannot be
in the future. Persist it with the job: it is an experiment input, not a value
that should be recomputed during a retry.

## Standard Competition Policy

`build_standard_experiment_spec()` turns the frozen hypothesis and `as_of_date`
into one `ExperimentSpec` before any data is fetched.

| Setting | Current policy |
| --- | --- |
| Test window | Four complete calendar years preceding `as_of_date` |
| Subperiods | First and second two-year halves of that window |
| Initial capital | `$100,000` |
| Position sizing | Equal weight, limited by hypothesis `max_positions` |
| Fill timing | Next trading day open |
| Direction | Long only |
| Baseline round-trip cost | 10 bps, split between entry and exit |
| Cost stress | 20 bps round trip |
| Delay stress | One additional trading day |
| Baseline liquidity model | `daily_ohlcv_v1`: lagged daily-OHLCV spread and impact at 1× multipliers |
| Liquidity stress | One preregistered `liquidity_2x` run with both multipliers at 2× |
| Liquidity guardrail | Reject a fill above 10% of its lagged `ADV20`; no skipped-order fallback |
| Liquidity warmup | At least 30 business days, in addition to any longer strategy warmup |
| Benchmark | The frozen hypothesis benchmark, run as buy-and-hold |
| Data semantics | Daily, adjusted Yahoo Finance bars, explicit inclusive dates |
| Parameter variants | Empty for direct Validation jobs; preregistered completed sibling configurations for Research family baselines |

The standard builder defaults parameter variants to an empty tuple for direct
Validation jobs. Research callers may pass variants that were frozen before
validation data acquisition. Adding any other verdict-affecting variant belongs
at the specification boundary; investigators must never create one after seeing
results.

For each fill, the frozen liquidity model uses exactly the 21 completed bars
strictly before it. It takes the median of the latest 20 two-day
Corwin–Schultz full-spread estimates (floored at zero), `ADV20` as median
adjusted-close times volume, and sample daily volatility from 20 log returns.
A buy or cover pays the reference price multiplied by
`1 + spread_leg + impact_leg`; a sell or short receives the reference price
multiplied by `1 - spread_leg - impact_leg`. The 10/20-bps transaction fees
remain separate from this adverse-fill adjustment. Missing lagged history,
insufficient positive volume, invalid values, excessive participation, or a
non-positive adjusted fill yields `INSUFFICIENT_EVIDENCE`, never a fallback
fill.

## Data and Backtest Boundary

`ValidationExperimentRunner` requests the union of the strategy universe and
benchmark through `HistoricalDataProvider`. An acquisition attempt makes one
provider request; transient failures may cause another attempt, but every
completed experiment retains and reuses only the single successful snapshot.
Production uses `YFinanceDataProvider`; tests use
`InMemoryHistoricalDataProvider`.

The adapter:

- converts the contract's inclusive end date to Yahoo Finance's exclusive end
  argument;
- includes declared warmup history for signal calculation;
- normalizes symbols, dates, OHLC, adjusted close, and volume into immutable
  `MarketBar` rows;
- canonicalizes insignificant Yahoo adjustment roundoff when Open or Close is
  effectively equal to a reported Low or High, while rejecting materially
  inconsistent OHLC bars;
- records the exact request, retrieval time, installed provider version,
  per-symbol coverage, warnings, and a canonical data hash; and
- rejects a snapshot that does not cover every strategy and benchmark symbol
  in the test window.

Every baseline, benchmark, cost stress, delay stress, liquidity stress,
subperiod, parameter variant, and execution retry uses that same in-memory
snapshot. The persisted result contains snapshot metadata and the data hash,
not the raw bars. It can therefore detect provider revisions but cannot replay
a completed job exactly after Yahoo changes its history.

The runtime-owned engine lives in `agent_runtime/backtest/` and imports nothing
from `alpha_agents`. The strategy sandbox applies static look-ahead checks,
executes `generate_signals(data, parameters)` under time and process-memory
limits, and checks prefix invariance. The engine simulates orders on each
symbol's own next trading date, applies the fixed daily-OHLCV spread/impact
adjustment only from lagged bars, includes terminal liquidation fees, and
returns explicit equity, return, drawdown, portfolio-value, trade, warning, and
metric contracts. Trades retain entry/exit reference and executed prices,
spread and impact costs, lagged ADV, volatility, and participation diagnostics.

## Evidence and Investigator Boundaries

Completed execution creates one frozen `ValidationEvidence` object:

```text
ValidationEvidence
├── experiment   identity, dates, hashes, warnings, and limitations
├── performance  metrics, cumulative returns, and derived analyses
├── risk         metrics, drawdown series, and derived analyses
└── robustness   variants, subperiods, liquidity assumptions/costs, and comparisons
```

`ValidationRunContext` copies the completed result into job-local state, keeps
core evidence immutable, and allows only typed derived analyses to be appended.
An `analysis_id` hashes the calculation name, experiment ID, specification
hash, constrained parameters, and source evidence paths. Repeating an identical
calculation reuses the existing analysis.

The investigators run concurrently and receive compact, domain-specific prompt
contexts. Scalar metrics remain intact; long series are represented by their
canonical path, period, row count, extrema, and bounded preview. Full data stays
in the workflow result for calculations and report compilation.

| Investigator | Available job-bound tools |
| --- | --- |
| Performance | Attribution by symbol, rolling performance for 21/63/126 days, concentration by `top_n` |
| Risk | Drawdown episodes, tail metrics at 90/95/99%, worst 5/21/63-day periods |
| Robustness | Compare frozen subperiods and execution assumptions, including 2× liquidity stress; summarize baseline spread/impact costs by symbol |

When preregistered parameter variants exist, the Robustness Investigator also
receives a constrained parameter-comparison tool. Direct Validation jobs with
no variants retain the smaller tool surface.

Built-in agent tools are disabled. A tool accepts only `experiment_id` and a
small constrained parameter set; it cannot accept raw arrays or source code,
fetch data, invoke the engine, mutate core evidence, write narrative, or create
a plot.

Each investigator returns exactly two to four typed conclusions with canonical
evidence paths. `references.py` permits shared experiment metadata plus only the
investigator's domain paths and derived paths actually registered in the
current experiment. Unknown, cross-domain, and cross-experiment references are
rejected.

Derived evidence does not feed the verdict as a separate opinion or fourth
input. A calculation returns its path and compact preview to the investigator
that requested it. That investigator interprets it and may cite the path in a
conclusion. Verdict synthesis receives the three validated reports and the path
names cited by those reports; the report compiler later resolves those paths
against core and derived evidence to build the displayed views.

## Verdict and Report Compilation

The verdict agent sees the three validated investigator reports and their cited
paths, not the raw daily series. It returns one of:

```text
SUPPORTED
MIXED
NOT_SUPPORTED
INSUFFICIENT_EVIDENCE
```

A completed verdict must cite returned conclusion IDs and evidence already
cited by those conclusions. It cannot introduce an unsupported claim or a path
from another experiment.

`compile_validation_report()` is deterministic lookup and presentation code.
It preserves investigator and verdict text, resolves each unique cited path
once, links the resulting view to every citing conclusion, and uses a fixed
renderer mapping:

| Evidence | View |
| --- | --- |
| Scalar experiment, performance, and risk fields | Metric card |
| Cumulative or rolling returns | Line chart |
| Drawdown series | Area chart |
| Attribution, concentration, worst periods, robustness comparisons, and liquidity costs by symbol | Bar chart |
| Drawdown episodes, subperiod data, frozen liquidity model, warnings, and limitations | Table |
| Tail analysis | Metric card |

The compiler never calculates a missing value, rewrites conclusions, ranks
claims, or lets an agent supply a chart specification. Its output is a frozen
`CompiledValidationReport` whose views exactly cover the evidence references in
the investigator conclusions.

## Failure, Retry, and Idempotency Rules

| Boundary | Current behavior |
| --- | --- |
| Market-data acquisition | Up to `VALIDATION_ACQUISITION_MAX_ATTEMPTS` attempts; default 3; retries only transient provider errors |
| Experiment execution | Up to 3 attempts; retries only transient execution errors and reuses the same frozen snapshot |
| Investigator response | One response repair after a malformed JSON, role, or evidence-reference failure; invocation failures get one retry; tool-configuration failures do not consume either budget |
| Verdict response | One repair after an invocation, schema, conclusion-reference, or evidence-reference failure |

Each investigator begins with its constrained, job-bound tools. If that primary
path exhausts an invocation or response budget, or cannot configure a tool, the
workflow rebuilds the compact context from the current append-only evidence and
makes one tool-free fallback call. This lets any successfully computed derived
analysis remain available to the fallback report. A successful fallback is
preserved as the normal investigator report with a standardized limitation and
dedicated lifecycle events. If it also fails, the investigator and validation
job fail with both the primary and fallback causes recorded; the workflow never
fabricates a partial investigator report or verdict.

The workflow creates one job-local `ValidationExperimentRunner`, which caches
by `experiment_id`. Repeating the same ID and `spec_hash` on that runner returns
the cached result; reusing the ID with a different hash raises
`ExperimentIdentityError`. The convenience function
`run_validation_experiment()` instead wraps a module-level default runner and
is not the execution path used by `run_validation_pipeline()`.

If acquisition or execution cannot complete, the result is
`insufficient_evidence`. It contains the frozen specification, structured
failure, warnings, and attempt history, but no partial completed runs or core
evidence. Investigators are skipped, the verdict is
`INSUFFICIENT_EVIDENCE`, and the compiled report has no evidence views.

## Runtime, Persistence, and Isolation

`JobSpec.workflow_kind` selects `analyst`, `research`, or `validation`;
`analyst` remains the backward-compatible default. `run_workflow()` returns
schema version `1` of a discriminated `JobResultEnvelope`:

```text
analyst_text   -> AnalystTextResult
validation_run -> ValidationRunResult
research_campaign -> ResearchCampaignResult
```

`ValidationRunResult` is self-contained: it carries the frozen experiment and
canonical evidence, all investigator reports, the verdict, and the compiled
report. The worker serializes the envelope as JSON, base64-encodes it across the
sandbox stdout boundary, validates it on decode, and stores the typed result in
`JobRecord`. Old persisted analyst strings are upgraded to an analyst envelope
when read.

Each job runs in a fresh workflow container. The sandbox receives bounded Yahoo
timeout/retry settings and the configured workflow network, but not Redis or
Docker credentials. Validation lifecycle traces cover specification,
acquisition, execution, each investigator, verdict, and report completion.

## Code Map

| File or package | Owns | Change it when |
| --- | --- | --- |
| `agent_runtime/workflow/validation/models.py` | Frozen validation contracts and cross-field invariants | Adding or changing any hypothesis, spec, evidence, report, or verdict field |
| `agent_runtime/workflow/validation/specification.py` | Standard dated competition policy | Changing default windows, costs, delays, portfolio rules, or preregistered variants |
| `agent_runtime/backtest/contracts.py` | Provider-independent market-data request | Changing market-data semantics |
| `agent_runtime/backtest/data.py` | Yahoo/in-memory providers, normalization, coverage, and data hashing | Changing acquisition or snapshot provenance |
| `agent_runtime/backtest/sandbox.py` | Strategy validation and isolated signal execution | Changing the executable strategy contract or safety checks |
| `agent_runtime/backtest/engine.py` and `metrics.py` | Deterministic simulation and numerical results | Changing fills, accounting, or core backtest mathematics |
| `agent_runtime/workflow/validation/experiment.py` | Spec validation, one-snapshot runs, retries, idempotency, and core evidence | Adding a run kind or mapping engine output into evidence |
| `agent_runtime/workflow/validation/calculations.py` | Pure derived calculations | Adding financial analysis with no agent or storage concerns |
| `agent_runtime/workflow/validation/context.py` and `tools.py` | Append-only job state and constrained wrappers | Registering a new derived analysis or agent tool |
| `agent_runtime/workflow/validation/contexts.py` | Compact investigator payloads | Changing what an investigator sees |
| `agent_runtime/workflow/validation/references.py` | Public reportable paths and domain authorization | Making new evidence citable |
| `agent_runtime/workflow/validation/prompts.py` and `team.py` | Agent instructions, capabilities, sequencing, repairs, and traces | Changing investigator or verdict behavior |
| `agent_runtime/workflow/validation/report.py` | Fixed path resolution and view selection | Making citable evidence renderable |
| `agent_runtime/workflow/validation/results.py` | Self-contained final validation result | Changing final artifact composition |
| `agent_runtime/models.py` and `workflow/base.py` | API/job input, routing, and result envelope | Changing the external workflow contract |
| `agent_runtime/sandbox_runner.py` and `workflow_runner.py` | Container isolation and result transport | Changing runtime controls or the process boundary |
| `frontend/src/api/runtimeTypes.ts` and `runtimeClient.ts` | Browser copies of runtime requests and result envelopes | Keeping frontend types and submissions aligned with serialized Python contracts |
| `frontend/src/pages/admin/ValidationSubmission.tsx` and `AdminJobDetail.tsx` | Direct Validation form and current result inspector | Changing browser submission or rendering support |

## Safe Extension Sequences

When adding a new deterministic investigator analysis:

1. Add explicit frozen result models in `models.py`.
2. Implement and unit-test the pure mathematics in `calculations.py`.
3. Add append/reuse support in `context.py`.
4. Add a constrained wrapper in `tools.py` and expose it only to its owning
   investigator in `team.py`.
5. Compact it for prompts in `contexts.py`.
6. Register its canonical evidence path in `references.py`.
7. Add lookup and a fixed view type in `report.py`.
8. Test calculation, reuse identity, role isolation, reference validation, and
   deterministic compilation.

When adding a verdict-affecting experiment variant:

1. Add or reuse a frozen variant contract in `models.py`.
2. Preregister it in `specification.py`; do not let an investigator create it.
3. Execute it from the existing snapshot in `experiment.py`.
4. Map it into core robustness evidence.
5. Add a pure comparison and constrained tool only if investigators need a
   derived comparison.
6. Update reference registration, rendering, fixtures, golden hashes, and
   experiment tests together.

When changing a serialized contract, update the Python Pydantic models, runtime
transport tests, frontend TypeScript types, fixtures, and any canonical hash
expectations in the same change.

## Test Map

| Concern | Primary tests |
| --- | --- |
| Frozen models, canonical hashes, standard spec, and Antigravity tool schema | `agent_runtime/tests/test_validation_models.py` |
| Market normalization, strategy safety, lagged liquidity fills, accounting, and metrics | `agent_runtime/tests/test_backtest_engine.py` |
| One-snapshot experiment execution, liquidity stress, variants, retries, and idempotency | `agent_runtime/tests/test_validation_experiment.py` |
| Derived calculations, liquidity-cost attribution, append-only state, and deterministic reuse IDs | `agent_runtime/tests/test_validation_context.py` |
| Compact prompts and role-specific evidence paths | `agent_runtime/tests/test_validation_contexts.py` |
| Concurrent investigators, tool isolation, repairs, verdicts, and traces | `agent_runtime/tests/test_validation_team.py` |
| Evidence resolution and deterministic report views | `agent_runtime/tests/test_validation_report.py` |
| Job routing and complete result preservation | `agent_runtime/tests/test_runtime_validation_routing.py` |
| Sandbox envelope transport | `agent_runtime/tests/test_runtime_sandbox_runner.py` and `test_runtime_workflow_runner.py` |
| Opt-in real Yahoo boundary | `agent_runtime/tests/test_validation_network_smoke.py` |

Run the offline runtime suite with:

```bash
uv run pytest -q agent_runtime/tests
```

The live Yahoo test is intentionally opt-in because provider availability and
history are external state:

```bash
RUN_VALIDATION_NETWORK_SMOKE=1 uv run pytest -q \
  agent_runtime/tests/test_validation_network_smoke.py
```

An end-to-end workflow-image run additionally needs Docker, the configured
runtime stack/network, valid model credentials, and available model quota.

## Known Integration Gaps and Non-goals

- The narrative Analyst workflow does not yet construct `ResearchTeamInput`;
  typed Research campaigns are submitted directly through the runtime API.
- Direct Validation API jobs accept `FrozenHypothesis` and cannot submit
  parameter variants through `ValidationJobRequest`. Internal Python callers
  may preregister variants at the specification boundary; the implemented
  Research campaign uses that path for completed sibling configurations.
- `frontend/src/pages/admin/ValidationSubmission.tsx` and
  `frontend/src/api/runtimeTypes.ts` mirror the executable `FrozenHypothesis`
  fields used by the direct Validation API.
- The admin Validation result page preserves verdicts, provenance, conclusions,
  and compiled evidence, but currently displays each compiled view as labeled
  JSON. It does not yet dispatch `metric_card`, line-, area-, bar-, and table
  view types to visual renderers.
- The frontend has a dedicated Research campaign submission view and dispatches
  `research_campaign` results to a campaign-specific inspector with nested
  Validation reports.
- Raw normalized bars are job-local and are not persisted for exact historical
  replay.
- Daily OHLCV proxies cannot reproduce intraday quotes, order-book depth, queue
  position, partial fills, or multi-day execution. Orders above 10% of lagged
  ADV are outside the supported model. Short selling is disabled, so borrow
  availability and costs are not applicable.
- There is no generic evidence database or artifact registry; canonical
  evidence is stored inside `ValidationRunResult`.
- Investigators cannot run exploratory variants, arbitrary Python, external
  data tools, or model-authored chart specifications.
- Yahoo availability and model quota remain operational dependencies for a
  live end-to-end job; the ordinary test suite uses deterministic in-memory
  data and mocked agent responses.
