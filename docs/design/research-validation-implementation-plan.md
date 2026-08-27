# Simplified Research-to-Validation Implementation Plan

**Status: Steps 1–3 are implemented; Steps 4–10 remain approved target work.** Code
and tests remain the source of truth for current behavior. This document is the
implementation handoff for adding the runnable Research workflow and connecting
its finalists to the existing Validation Team.

The target workflow is deliberately bounded:

```text
Typed ResearchTeamInput
  -> Thesis Researcher: 2 theses
  -> Strategy Researcher: 2 strategies x 3 parameter sets
  -> deterministic preflight and one repair
  -> 6 discovery experiments
  -> deterministic eligibility and diagnostics
  -> Strategy Selector: 1 finalist per strategy
  -> Validation Team for up to 2 finalists
  -> deterministic final campaign gate
```

This design has one Thesis Researcher, one Strategy Researcher, and one Strategy
Selector. It intentionally has no Research Critic, Selection Auditor, parallel
Strategy Researchers, Pareto optimizer, adaptive search, or large parameter
sweep. The system gains rigor from typed artifacts, deterministic checks,
complete trial accounting, and an untouched validation period rather than from
additional agents.

## Read First

Read these sources in order before changing code. The Research Team page now
documents its implemented Stage 1–3 foundation and the later target workflow; the
Analyst Team page remains a target handoff design. The Validation Team page and
runtime code describe implemented behavior.

### Architecture and status

1. [Research organization architecture](README.md) — current-versus-target
   organization and team boundaries.
2. [Research Team](research-team.md) — the approved target team structure and
   behavioral boundaries that this plan implements.
3. [Validation Team](validation-team.md) — maintained implementation guide and
   invariants for the existing validator.
4. [Agent runtime](../agent-runtime.md) — durable job routing, sandbox,
   persistence, and result transport.
5. [Analyst Team](analyst-team.md) — intended `ResearchTeamInput`; note that the
   typed Analyst handoff is not implemented.

### Runtime and agent patterns

6. [`agent_runtime/models.py`](../../agent_runtime/models.py) —
   `WorkflowKind`, job requests, result envelopes, and persistence contracts.
7. [`agent_runtime/workflow/base.py`](../../agent_runtime/workflow/base.py) —
   in-container workflow routing.
8. [`agent_runtime/workflow/agents.py`](../../agent_runtime/workflow/agents.py)
   — direct typed agents, response validation, and bounded repair.
9. [`agent_runtime/workflow/team.py`](../../agent_runtime/workflow/team.py) and
   [`prompts.py`](../../agent_runtime/workflow/prompts.py) — current Analyst
   implementation and unused Research skeleton.
10. [`validation/models.py`](../../agent_runtime/workflow/validation/models.py)
    — `FrozenHypothesis`, `ExperimentSpec`, parameter variants, evidence, and
    verdict contracts.
11. [`validation/specification.py`](../../agent_runtime/workflow/validation/specification.py),
    [`experiment.py`](../../agent_runtime/workflow/validation/experiment.py),
    and [`team.py`](../../agent_runtime/workflow/validation/team.py) — dated
    policy, deterministic execution, and investigator orchestration.
12. [`validation/results.py`](../../agent_runtime/workflow/validation/results.py),
    [`references.py`](../../agent_runtime/workflow/validation/references.py),
    and [`report.py`](../../agent_runtime/workflow/validation/report.py) —
    persisted results and evidence-backed report generation.
13. [`backtest/data.py`](../../agent_runtime/backtest/data.py),
    [`sandbox.py`](../../agent_runtime/backtest/sandbox.py),
    [`engine.py`](../../agent_runtime/backtest/engine.py), and
    [`metrics.py`](../../agent_runtime/backtest/metrics.py) — snapshots,
    executable strategy constraints, simulation, and calculations.

### API, transport, and UI

14. [`agent_runtime/sandbox_runner.py`](../../agent_runtime/sandbox_runner.py)
    and [`workflow_runner.py`](../../agent_runtime/workflow_runner.py) — job
    transport across the container boundary.
15. [`frontend/src/api/runtimeTypes.ts`](../../frontend/src/api/runtimeTypes.ts)
    and [`runtimeClient.ts`](../../frontend/src/api/runtimeClient.ts) — frontend
    mirrors of runtime contracts.
16. [`ValidationSubmission.tsx`](../../frontend/src/pages/admin/ValidationSubmission.tsx),
    [`AdminJobs.tsx`](../../frontend/src/pages/admin/AdminJobs.tsx), and
    [`AdminJobDetail.tsx`](../../frontend/src/pages/admin/AdminJobDetail.tsx) —
    patterns for minimal submission and result pages.

### Tests

17. [`agent_runtime/tests/fixtures/validation.py`](../../agent_runtime/tests/fixtures/validation.py)
18. [`test_validation_models.py`](../../agent_runtime/tests/test_validation_models.py)
19. [`test_validation_experiment.py`](../../agent_runtime/tests/test_validation_experiment.py)
20. [`test_validation_team.py`](../../agent_runtime/tests/test_validation_team.py)
21. [`test_runtime_validation_routing.py`](../../agent_runtime/tests/test_runtime_validation_routing.py)
22. [`test_runtime_sandbox_runner.py`](../../agent_runtime/tests/test_runtime_sandbox_runner.py)
23. [`test_runtime_workflow_runner.py`](../../agent_runtime/tests/test_runtime_workflow_runner.py)

## Target Contracts

Define the public contracts before implementing prompts, execution, or UI.
All verdict-affecting and selection-affecting models must be immutable Pydantic
models with `extra="forbid"`.

### Direct research input

Add a `ResearchJobRequest`:

```python
ResearchJobRequest:
    research_input: ResearchTeamInput
    as_of_date: date
```

Define the self-contained input:

```python
ResearchTeamInput:
    research_question: str
    analyst_reports: tuple[AnalystOutput, ...]
    evidence: tuple[ResearchEvidence, ...]

AnalystOutput:
    analyst: str
    findings: tuple[EvidenceFinding, ...]
    limitations: tuple[str, ...]

EvidenceFinding:
    evidence_id: str
    claim: str

ResearchEvidence:
    evidence_id: str
    observation_end_date: date
    data: dict[str, JsonValue]
```

Require every finding to resolve to exactly one evidence record. Reject:

- blank or duplicate evidence IDs;
- a finding with no matching evidence;
- evidence not referenced by any finding;
- non-JSON-safe evidence data; and
- evidence observed after the derived research cutoff.

The first implementation accepts this typed request directly. Do not redesign
the Analyst workflow as part of this work: it currently returns narrative
`analyst_text`, not a typed `ResearchTeamInput`. Direct input keeps the Research
implementation independently testable while preserving the future handoff.

### Thesis and strategy artifacts

Define:

```python
CandidateThesis:
    thesis_id: str
    claim: str
    mechanism: str
    rationale: str
    supporting_evidence: tuple[str, ...]
    conflicting_evidence: tuple[str, ...]
    falsification_criteria: tuple[str, ...]

ThesisResearchResult:
    status: COMPLETED | INSUFFICIENT_EVIDENCE
    theses: tuple[CandidateThesis, ...]
    limitations: tuple[str, ...]
```

A completed thesis result contains exactly two theses. An insufficient result
contains fewer than two and stops the workflow rather than manufacturing an
unsupported second thesis.

Define one three-point parameter neighborhood per strategy:

```python
StrategyParameterSet:
    parameter_set_id: low | base | high
    parameters: dict[str, ScalarParameter]
    rationale: str

StrategyFamilySpec:
    family_id: str
    thesis_id: str
    rationale: str
    universe: tuple[str, ...]
    benchmark: str
    signal_description: str
    entry_rule: str
    exit_rule: str
    holding_period: str | None
    strategy_code: str
    warmup_trading_days: int
    max_positions: int
    parameter_sets: tuple[StrategyParameterSet, ...]
    limitations: tuple[str, ...]
    family_hash: computed str

StrategyResearchResult:
    families: tuple[StrategyFamilySpec, ...]
```

A valid result contains one family per thesis, exactly three parameter sets in
`low`, `base`, `high` order, and identical parameter names across the sets. At
least one scalar value must differ between every pair. A structural change to
signal, entry, or exit logic is a different family, not a parameter set.

The prompt requires the Strategy Researcher to perform an internal consistency
check before returning JSON, but that checklist is not a durable artifact.
Assumptions and expected failure regimes are recorded together as
`limitations`. Deterministic code computes and persists `family_hash` only
after preflight; it is never accepted from the agent.

### Discovery artifacts

Define:

```python
CampaignWindows:
    discovery_start_date: date
    discovery_end_date: date
    validation_start_date: date
    validation_end_date: date
    research_cutoff_date: date  # computed as discovery_end_date

DiscoveryExperimentSpec:
    campaign_id: str
    market_data: MarketDataRequest
    subperiods: tuple[SubperiodSpec, ...]
    candidates: tuple[DiscoveryCandidateSpec, ...]
    portfolio: PortfolioSpec
    cost_stress: CostVariantSpec
    delay_stress: DelayVariantSpec
    engine_version: str
    spec_hash: computed str

DiscoveryRunSummary:
    run_id: str
    metrics: BacktestMetrics
    warnings: tuple[str, ...]

DiscoveryCandidateResult:
    candidate_id: str
    status: COMPLETED | FAILED
    baseline: DiscoveryRunSummary | None
    cost_stress: DiscoveryRunSummary | None
    delay_stress: DiscoveryRunSummary | None
    subperiods: tuple[DiscoveryRunSummary, ...]
    warnings: tuple[str, ...]
    eligibility_failures: tuple[str, ...]
    failure: ExperimentFailure | None

DiscoveryResult:
    specification: DiscoveryExperimentSpec
    snapshot: MarketDataSnapshotMetadata | None
    benchmark: tuple[DiscoveryRunSummary, ...]
    candidates: tuple[DiscoveryCandidateResult, ...]
    diagnostics: tuple[SelectionDiagnostics, ...]
    failure: ExperimentFailure | None
```

`MarketDataRequest` is the single source of discovery dates. `PortfolioSpec`
contains the baseline capital and transaction cost, while the two variant
specifications contain the stress settings. Deterministic code computes and
persists `spec_hash`; callers and agents cannot supply it.

Full `BacktestResult` objects remain job-local while eligibility, diagnostics,
and evidence paths are calculated. The persisted campaign stores compact run
summaries instead of dozens of repeated equity and trade series. Candidate
family and parameter identities resolve through `candidate_id` in the frozen
specification rather than being duplicated in every result.

Add immutable `SelectionDiagnostics`, `StrategySelection`, and
`ValidationCandidate` models. Each selection reason must reference registered
discovery evidence paths; narrative alone cannot establish eligibility.

`ValidationCandidate` wraps:

- the selected `FrozenHypothesis` baseline;
- the other successfully executed configurations from the family as
  preregistered `ParameterVariantSpec` objects; and
- compact discovery lineage containing campaign, family, candidate, and spec
  hashes.

### Campaign result

Define a self-contained `ResearchCampaignResult`:

```python
FinalistValidationResult:
    hypothesis_id: str
    discovery_rank: int
    result: ValidationRunResult

ResearchCampaignResult:
    outcome: CampaignOutcome
    campaign_id: str
    windows: CampaignWindows
    theses: tuple[CandidateThesis, ...]
    strategy_families: tuple[StrategyFamilySpec, ...]
    discovery: DiscoveryResult | None
    selection: StrategySelection | None
    finalists: tuple[ValidationCandidate, ...]
    validations: tuple[FinalistValidationResult, ...]
    selected_hypothesis_id: str | None
    limitations: tuple[str, ...]
```

`CampaignOutcome` is the one terminal status for both campaign completion and
final selection. It must distinguish:

- `SUPPORTED`;
- `MIXED_FALLBACK`;
- `INSUFFICIENT_RESEARCH_EVIDENCE`;
- `DISCOVERY_INSUFFICIENT_EVIDENCE`;
- `NO_ELIGIBLE_FINALISTS`; and
- `NO_VALIDATED_STRATEGY`.

## Workflow Invariants

The implementation must preserve all of these boundaries:

- One Thesis Researcher and one Strategy Researcher run sequentially.
- There is no Research Critic or Selection Auditor.
- Strategy generation and repair finish before discovery data is acquired.
- Only deterministic preflight errors may trigger one Strategy Researcher
  repair.
- No strategy, source code, rule, universe, or parameter changes after the
  discovery specification is frozen.
- A campaign contains at most two strategies and six configurations.
- Discovery and validation test dates never overlap.
- Strategy code receives only per-symbol daily OHLCV data.
- Agents cannot acquire data, execute backtests, calculate metrics, construct
  experiment dates, or mutate a specification.
- Validation variants measure sensitivity and can never replace the baseline.
- The final campaign gate uses discovery rank and verdict labels, never a new
  ranking over validation metrics.
- Existing Analyst and direct Validation jobs remain backward compatible.

## Implementation Steps

### Step 1 — Add research contracts and date policy (Implemented)

Implemented in `agent_runtime/workflow/research/__init__.py`, `models.py`, and
`specification.py`, with offline coverage in
`agent_runtime/tests/test_research_models.py`.

The package defines strict immutable direct-input and future workflow artifacts,
reusing established validation contracts such as `ScalarParameter`,
`FrozenHypothesis`, `ParameterVariantSpec`, `MarketDataRequest`, and
`SubperiodSpec`. It validates evidence-ID resolution and JSON-safe evidence,
enforces the research cutoff before agent invocation, fixes thesis/family/
parameter-set cardinalities, and canonicalizes family and discovery-spec hashes.

The deterministic date builder returns one `CampaignWindows` value:

- validation is the four complete calendar years before `as_of_date`;
- discovery is the eight complete calendar years immediately before
  validation;
- research cutoff equals discovery end;
- discovery contains four consecutive two-year subperiods.

For any `as_of_date` in 2026, assert:

```text
discovery       2014-01-01 through 2021-12-31
research cutoff 2021-12-31
validation      2022-01-01 through 2025-12-31
```

The builder derives `research_cutoff_date` from the discovery end date.
Deterministic helpers canonicalize each preflight-approved family and discovery
specification, including source code, parameter sets, universe, benchmark,
dates, execution assumptions, and engine version in the relevant hash payloads.

`agent_runtime/tests/test_research_models.py` covers:

- date derivation and leap-year boundaries;
- evidence-ID resolution and cutoff enforcement;
- exact thesis, family, and parameter-set cardinality;
- identical parameter names across `low`, `base`, and `high`;
- immutable models and rejected unknown fields; and
- canonical serialization and hashes.

### Step 2 — Implement the two typed research agents (Implemented)

Create `research/prompts.py` and `research/team.py`. Use direct typed agents via
`build_direct_agent_config()` and `run_agent_with_response_model()`; do not add
Research subagents to the old skeleton.

Implement `run_thesis_researcher()`:

- receives validated question, reports, and evidence;
- produces exactly two completed evidence-backed theses;
- preserves counterevidence and analyst limitations;
- cites only input evidence IDs; and
- returns structured insufficient evidence instead of inventing a thesis.

Implement `run_strategy_researcher()`:

- receives both theses and their referenced evidence;
- produces one distinct OHLCV family per thesis;
- produces `low`, `base`, and `high` parameter bundles;
- emits executable `generate_signals(data, parameters)` source;
- records assumptions and expected failure regimes in one `limitations` field;
  and
- performs an internal self-check before returning its typed output.

The Strategy Researcher prompt must require:

- explicit signal, entry, exit, holding, universe, and benchmark semantics;
- per-symbol logic compatible with the current engine;
- access only to `date`, `open`, `high`, `low`, `close`, `adj_close`, and
  `volume`;
- meaningful neighboring configurations around an evidence-backed base;
- consistency among prose, parameters, and code;
- no claims or guesses about backtest performance; and
- a final checklist review before returning JSON, without persisting that
  checklist as an artifact.

Add `agent_runtime/tests/test_research_team.py` covering valid typed responses,
JSON repair, invalid thesis references, duplicate families, unavailable data
requirements, incomplete parameter sets, insufficient evidence, and lifecycle
traces.

Implemented in `agent_runtime/workflow/research/prompts.py` and `team.py`.
Both roles are direct tool-free agents with one typed-response repair budget and
lifecycle traces. The Thesis Researcher receives the complete validated input;
the Strategy Researcher receives the completed theses and only their referenced
evidence. Deterministic response validators reject external evidence IDs,
unavailable strategy evidence, a family for an unknown or missing thesis,
agent-supplied family hashes, and reused source code across the two families.

### Step 3 — Add deterministic strategy preflight (Implemented)

Create `research/preflight.py`.

For every candidate configuration:

1. Run the existing static strategy-code validation.
2. Verify the exact `generate_signals(data, parameters)` signature.
3. Extract statically addressed parameter keys from the AST.
4. Reject missing, undeclared, or dynamically addressed parameters.
5. Dry-run against deterministic synthetic OHLCV data.
6. Retain the existing process timeout, memory limit, signal validation, and
   prefix-invariance checks.
7. Validate symbols, benchmark, warmup, and maximum positions.
8. Verify that the three parameter bundles are distinct.

Aggregate failures into one typed report. If any family fails, give the same
Strategy Researcher one repair attempt containing only the deterministic error
messages, then preflight the complete repaired output again.

After exhausted repair, reject invalid families without replacements. Continue
with one valid family if available; return insufficient research evidence if
none survive. Compute and freeze family hashes immediately after preflight. No
code path may repair or regenerate strategies after this boundary.

Add `agent_runtime/tests/test_research_preflight.py` covering safe code,
look-ahead rejection, parameter-key extraction, dry-run failure attribution,
successful repair, exhausted repair, frozen hashes, and enforcement that no
discovery runner starts early.

Implemented in `agent_runtime/workflow/research/preflight.py`. Preflight uses
the existing restricted signal sandbox against fixed synthetic per-symbol daily
OHLCV data. It returns immutable family/configuration reports, accepts only
literal parameter-map keys, verifies every low/base/high bundle, and freezes
only families that pass. `run_strategy_preflight()` permits exactly one full
Strategy Researcher repair before discovery; its repair prompt contains the
previous candidate plus deterministic preflight errors, never market data or
backtest results.

### Step 4 — Implement the bounded discovery runner

Create `research/experiment.py`. Use `HistoricalDataProvider` and
`BacktestEngine.run_from_snapshot()` directly; discovery must not invoke the
Validation Team or its investigators.

Execution order:

1. Build one request for the union of both universes and benchmarks using the
   maximum warmup.
2. Acquire and normalize exactly one snapshot.
3. Validate required symbol and date coverage.
4. Run the benchmark for the full window and four subperiods.
5. Run each surviving `low`, `base`, and `high` configuration with:
   - 10 bps baseline cost;
   - 20 bps cost stress;
   - one additional trading-day delay; and
   - four two-year subperiods.
6. Reuse the same snapshot object for every run.
7. Record candidate failures independently and continue other candidates.
8. Retry only transient acquisition or execution errors without changing the
   frozen specification.

Keep complete `BacktestResult` objects in memory only as long as needed to
calculate eligibility, diagnostics, and registered evidence. Persist a
`DiscoveryRunSummary` for each required run and benchmark period. This retains
all selection inputs while avoiding repeated price, equity, position, and trade
series in the campaign payload.

A configuration is eligible only when:

- baseline, cost, delay, and all subperiod runs complete;
- baseline has at least 20 completed trades;
- total return remains positive at 20 bps; and
- at least three of four subperiod Sharpe ratios are positive.

A family is eligible only when at least two of its three configurations are
eligible.

Add `agent_runtime/tests/test_research_experiment.py` covering one provider
acquisition, snapshot object reuse, dates, six-candidate cap, run assumptions,
partial failures, eligibility edges, identity reuse, retry behavior, and proof
that persisted summaries contain no raw equity, position, or trade series.

### Step 5 — Add diagnostics and Strategy Selector

Create `research/selection.py` plus compact selector-context models.

Deterministic code calculates and registers evidence paths for:

- positive subperiod count;
- worst-subperiod Sharpe and subperiod Sharpe range;
- share of total profit attributable to the strongest subperiod;
- stressed return and degradation under cost and delay;
- maximum drawdown;
- baseline trade count; and
- agreement among the three family configurations.

Store these diagnostics inside `DiscoveryResult`, beside the compact run
summaries from which they were derived.

The typed Strategy Selector:

- receives compact metrics and warnings, never raw price or equity series;
- selects exactly one eligible configuration per eligible family;
- cannot select an ineligible configuration or family;
- orders one or two finalists;
- cites registered discovery evidence paths; and
- prioritizes subperiod stability, execution resilience, and drawdown control
  over maximum full-window return.

Permit one response repair for invalid structure or references. Convert each
selection into a `FrozenHypothesis`. Attach the other successfully executed
family configurations as preregistered parameter variants. If no family is
eligible, return `NO_ELIGIBLE_FINALISTS` without invoking validation.

Add `agent_runtime/tests/test_research_selection.py` covering compactness,
eligibility enforcement, one selection per family, reference authorization,
repair, frozen-hypothesis construction, parameter variants, and zero/one/two
finalist results.

### Step 6 — Extend validation for preregistered variants

Extend these APIs without breaking current callers:

- `build_standard_experiment_spec()`;
- `run_validation_pipeline()`;
- `ValidationTeamContext`; and
- Robustness Investigator tool registration.

Accept optional preregistered `ParameterVariantSpec` objects. Default to an
empty tuple for direct Validation jobs so current specifications and hashes
remain unchanged.

Expose the existing parameter-comparison calculation to the Robustness
Investigator when variants exist. Require every variant to use baseline
parameter names and the identical baseline code. Freeze variants before market
data acquisition. The validation baseline identity must never depend on variant
performance.

Update evidence-reference registration and deterministic report rendering only
where current parameter-comparison support is incomplete.

Extend existing validation tests to cover backward-compatible empty variants,
research-origin variants, same-snapshot execution, investigator tool isolation,
citable and renderable comparison paths, and baseline immutability.

### Step 7 — Implement the full validation campaign

Create `research/results.py` and the top-level campaign orchestration function.

For every ordered finalist:

1. Run the existing validation pipeline with its preregistered variants.
2. Wrap the complete `ValidationRunResult` with its `hypothesis_id` and
   discovery rank in `FinalistValidationResult`.
3. Continue when the other finalist returns insufficient evidence.

Run no more than two validation pipelines. Use sequential execution in the
first implementation.

Apply the final gate deterministically:

1. Choose the highest discovery-ranked `SUPPORTED` finalist.
2. If none is supported, choose the highest-ranked `MIXED` finalist and label
   it `MIXED_FALLBACK`.
3. Veto `NOT_SUPPORTED` and `INSUFFICIENT_EVIDENCE`.
4. Return no selected strategy when all finalists are vetoed.
5. Never reorder finalists using validation metrics.

Derive exactly one terminal `CampaignOutcome`: `SUPPORTED` when the selected
finalist is supported, `MIXED_FALLBACK` for the explicit fallback, or the
applicable no-result outcome from the earlier campaign boundary. Do not persist
a second status that can disagree with it.

Add `agent_runtime/tests/test_research_campaign.py` covering two validations,
one finalist, supported-first selection, mixed fallback, all vetoed, one
insufficient validation, no-finalist short circuit, one unambiguous terminal
outcome, finalist-to-result association, and complete preservation of individual
reports.

### Step 8 — Add routing, persistence, transport, and traces

Extend runtime contracts:

- add `RESEARCH` to `WorkflowKind`;
- add `research_request` to `JobSpec`;
- require exactly the request matching the selected workflow;
- add `research_campaign` to `JobResultEnvelope.kind`;
- add `ResearchCampaignResult` to the payload union; and
- route Research explicitly in `run_workflow()`.

Keep envelope schema version `"1"`: the discriminated kind is additive. Replace
the current binary payload validator with an explicit kind-to-model mapping.

Emit lifecycle traces for thesis research, strategy research, preflight and
repair, discovery specification/acquisition/execution, selection, each finalist
validation, and the final gate.

Update sandbox encoding/decoding, persistence, Redis round trips, API schemas,
and legacy analyst-result upgrades. Add
`agent_runtime/tests/test_runtime_research_routing.py` and extend model, store,
sandbox, workflow-runner, and API regression tests.

### Step 9 — Add a minimal admin UI

Add `/admin/research` with:

- research question;
- `as_of_date`;
- a JSON editor for Analyst reports and dated evidence;
- a seeded valid example;
- client-side JSON parsing and basic validation;
- Research job submission; and
- navigation from the Admin Jobs page.

Extend frontend types for the Research workflow, request, artifacts, campaign
result, and `research_campaign` envelope. Align the existing frontend
`FrozenHypothesis` type with required backend fields including strategy source,
warmup days, and maximum positions.

The compact result view must show:

- discovery, cutoff, and validation dates;
- two theses;
- two families and their six configurations;
- eligibility failures and diagnostics;
- ordered finalists;
- each validation verdict; and
- the selected strategy and single campaign outcome.

Do not add charts, a visual parameter editor, editable generated code, main-chat
integration, or polished campaign authoring in this phase.

Verify TypeScript, the production build, a seeded completed campaign, and a
no-finalist fixture.

### Step 10 — Align documentation and run final verification

After code is implemented, update:

- [Research Team](research-team.md) to describe the sequential implemented team
  and remove the critic;
- [Validation Team](validation-team.md) to document research-origin variants and
  campaign use;
- [Research organization architecture](README.md) to update its diagram and
  status table;
- [Agent runtime](../agent-runtime.md) to list the Research workflow and result
  kind; and
- [documentation index](../README.md) to mark the new implemented surface.

Run the narrow tests first, then the complete offline suite and frontend build:

```bash
uv run pytest -q agent_runtime/tests/test_research_models.py
uv run pytest -q agent_runtime/tests/test_research_preflight.py
uv run pytest -q agent_runtime/tests/test_research_experiment.py
uv run pytest -q agent_runtime/tests/test_research_selection.py
uv run pytest -q agent_runtime/tests/test_runtime_research_routing.py
uv run pytest -q agent_runtime/tests
npm run build --prefix frontend
```

Keep a live Yahoo campaign smoke test opt-in. Document its credentials, network,
Docker image, provider availability, model quota, and expected runtime.

## Failure and Retry Policy

| Boundary | Behavior |
| --- | --- |
| Invalid Research input | Reject before invoking an agent |
| Thesis response invalid | One typed-response repair; then fail the job |
| Insufficient thesis evidence | Set outcome `INSUFFICIENT_RESEARCH_EVIDENCE`; do not generate strategies |
| Strategy response/preflight invalid | One pre-result repair with deterministic errors only |
| Family still invalid | Reject that family without replacement |
| Data acquisition transient failure | Bounded retry with the frozen specification |
| Data coverage failure | Set outcome `DISCOVERY_INSUFFICIENT_EVIDENCE` |
| One candidate execution failure | Record failure and continue other candidates |
| Selector response invalid | One typed/reference repair; then fail the job |
| No eligible family | Set outcome `NO_ELIGIBLE_FINALISTS`; skip validation |
| One validation insufficient | Preserve it and continue the other finalist |
| All validation verdicts vetoed | Set outcome `NO_VALIDATED_STRATEGY` |

Operational retries must be idempotent. They reuse the same IDs, hashes,
parameters, dates, and snapshot. No retry may become a strategy-design retry
after results exist.

## Test Map

| Concern | Primary tests |
| --- | --- |
| Input, artifact, date, and hash contracts | `test_research_models.py` |
| Typed Thesis and Strategy agents | `test_research_team.py` |
| Static validation, dry-run, and repair boundary | `test_research_preflight.py` |
| Snapshot acquisition, six candidates, stresses, and eligibility | `test_research_experiment.py` |
| Diagnostics, evidence paths, and finalist selection | `test_research_selection.py` |
| End-to-end campaign and final verdict gate | `test_research_campaign.py` |
| Optional parameter variants and role isolation | Existing validation tests |
| Job models, routing, persistence, and transport | Runtime model/routing/store/sandbox tests |
| Admin submission and result rendering | Frontend type check, build, and component fixtures |

All financial calculations require deterministic synthetic fixtures with known
expected outputs. Agent tests use mocked responses; ordinary CI must not require
Yahoo, model credentials, Docker, or network access.

## Definition of Done

The implementation is complete when:

- a typed Research job can run without the Analyst Team being implemented;
- it produces no more than two theses, two families, and six configurations;
- every strategy repair happens before discovery results;
- discovery uses one eight-year snapshot and validation uses the separate
  recent four-year window;
- the Selector produces at most one finalist per family;
- up to two finalists run through the existing three-investigator Validation
  Team;
- parameter variants remain preregistered sensitivity evidence;
- the final selection uses discovery order and verdict labels, not validation
  metric ranking;
- discovery persistence contains compact metrics and failures, not repeated raw
  backtest series;
- every validation result is associated with its finalist and the campaign has
  exactly one terminal outcome;
- the complete campaign result survives API, sandbox, store, and frontend
  serialization;
- the minimal admin UI can submit and display the campaign;
- existing Analyst and direct Validation tests stay green; and
- current and target documentation accurately describe implementation status.

## Explicit Non-Goals

- Implementing the typed Analyst Team or Evidence Store.
- Feeding macro, fundamental, news, or sentiment features into strategy code.
- More than two strategies or three configurations per strategy.
- A Research Critic, Selection Auditor, adaptive optimizer, Pareto frontier,
  Deflated Sharpe Ratio, or Probability of Backtest Overfitting.
- Strategy repair after any discovery result exists.
- Parallel strategy generation or parallel validation.
- Main-chat integration, portfolio construction, deployment, or live trading.
- Exact raw Yahoo snapshot archival beyond current metadata and data hashing.
