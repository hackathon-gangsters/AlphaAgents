# Research Team Reliability Backlog

**Status: open engineering backlog.** This page records reliability risks in the
implemented Research-to-Validation campaign. It complements the maintained
[Research Team implementation guide](research-team.md); it does not redefine
current runtime behavior.

The findings were reviewed against the runtime code and offline tests on
2026-08-30. Keep the finding IDs stable when closing or splitting work so code,
tests, issues, and future design discussions can refer to the same risk.

## Reliability Target

A reliable campaign should satisfy all of these properties:

- a process, host, provider, or model failure cannot erase an already completed
  independent stage;
- retryable system failures and scientific `INSUFFICIENT_EVIDENCE` outcomes are
  represented separately;
- every side-effecting or expensive stage is idempotent and resumable;
- the exact evidence and market-data vintages behind a conclusion can be audited
  and replayed;
- resource use and elapsed time are bounded before a job is admitted; and
- every terminal failure identifies its stage, attempt, retryability, and retained
  artifacts.

## Priority Summary

| ID | Priority | Finding | Primary failure mode |
| --- | --- | --- | --- |
| `RT-R01` | P0 | The campaign has no durable stage checkpoints | A late failure erases all in-container progress |
| `RT-R02` | P0 | Normal workflow failures bypass Inngest retries | A transient sandbox failure becomes terminal |
| `RT-R03` | P0 | The global timeout is smaller than the allowed retry path | A valid long campaign is force-killed |
| `RT-R04` | P1 | Strategy workers use `fork` in a multithreaded process | Intermittent deadlock or false execution failure |
| `RT-R05` | P1 | Submission and job-state transitions are not atomic or leased | Orphaned, duplicated, or last-write-wins execution |
| `RT-R06` | P1 | Research evidence dates and provenance are caller assertions | Revised or future-known data can cross the cutoff |
| `RT-R07` | P1 | Raw market snapshots and durable audit artifacts are not retained | Exact replay is impossible and results expire |
| `RT-R08` | P1 | Market-data coverage validation is too weak | Partial histories and gaps make trials incomparable |
| `RT-R09` | Resolved | Adaptive item isolation | Valid siblings survive a rejected thesis or family |
| `RT-R10` | P1 | Selection and verdict agents are hard availability dependencies | Completed deterministic evidence can still become a failed job |
| `RT-R11` | P2 | Inputs, universes, prompts, and result transport are insufficiently bounded | Oversized jobs fail at container, model, memory, or transport boundaries |
| `RT-R12` | P2 | Campaign identity mixes deterministic input identity with nondeterministic runs | Different campaigns can share IDs and run namespaces |
| `RT-R13` | P2 | Failure classification and retained observability are too shallow | Operators cannot reliably diagnose or resume a failed stage |
| `RT-R14` | P1 | Tests do not exercise campaign-level recovery guarantees | Unit correctness can hide orchestration failure modes |

## Findings

### RT-R01 — No durable stage checkpoints

**Failure scenario:** thesis, strategy, discovery, selection, or the first
validation candidate completes, then a later stage crashes or times out.

**Current behavior:** all stage artifacts remain inside one sandbox process. The
child emits one result only after the entire workflow returns. Validation results
are accumulated in a local list, and an exception from any validation candidate is re-raised.
The campaign model requires every selected validation candidate to have a validation result,
so it cannot serialize partial progress. A failure while validating validation candidate B
therefore discards the completed result for validation candidate A.

**Code context:**

- [`run_research_campaign()`](../../agent_runtime/workflow/research/workflow.py#L69-L171)
  owns the complete in-process sequence.
- [`workflow_runner.main()`](../../agent_runtime/workflow_runner.py#L22-L33)
  emits only one final base64 result and has no job-store access.
- [`run_validation_campaign()`](../../agent_runtime/workflow/research/results.py#L38-L121)
  stores completed validation candidates only in a local list and re-raises failures.
- [`ResearchCampaignResult.campaign_references_must_be_consistent()`](../../agent_runtime/workflow/research/models.py#L1073-L1128)
  rejects a selection with missing validation records.
- Existing sequential-success coverage is in
  [`test_research_campaign.py`](../../agent_runtime/tests/test_research_campaign.py#L149-L219);
  it does not exercise recovery after validation candidate B fails.

**Required direction:** make thesis, strategy/preflight, discovery, selection,
and each validation candidate validation separate durable, idempotent steps. Persist each
immutable artifact before launching its consumer. Represent execution status
separately from research outcome, and allow a campaign to retain completed
validation candidates while another is retrying or terminally failed.

**Done when:** killing the worker after any stage and restarting it resumes from
the last persisted artifact without rerunning completed model calls, market-data
experiments, or validation candidate validations.

### RT-R02 — Inngest retries do not cover normal workflow failures

**Failure scenario:** the sandbox fails because of a transient provider error,
container startup problem, agent invocation error, or timeout.

**Current behavior:** the Inngest function declares two retries, but
`execute_job()` catches ordinary sandbox exceptions, records `FAILED`, and
returns normally. Inngest therefore sees a successfully completed step and does
not apply its configured retry policy. Only failures outside that catch path,
such as some store failures, can reach Inngest as failed execution.

**Code context:**

- The retry declaration is on
  [`run_agent_workflow`](../../agent_runtime/inngest_function/agent_workflow.py#L35-L44).
- The exception-to-normal-return conversion is in
  [`execute_job()`](../../agent_runtime/inngest_function/agent_workflow.py#L47-L78).
- [`test_execute_job_sandbox_error()`](../../agent_runtime/tests/test_runtime_functions.py#L62-L73)
  asserts the failed record but does not assert an outer retry.

**Required direction:** classify exceptions as retryable or terminal. Persist an
attempt record, then re-raise retryable failures so the durable executor owns the
retry. Terminal contract or scientific failures should be stored without retry.
Make repeated execution idempotent before enabling this behavior.

**Done when:** a fault-injection test proves that a transient sandbox failure is
retried, a deterministic invalid request is not retried, and both paths preserve
consistent job state and attempt history.

### RT-R03 — Global timeout and stage retry budgets conflict

**Failure scenario:** model calls are slow or consume their repair/fallback
budgets, especially for two sequential validation candidates.

**Current behavior:** the sandbox has a 1,800-second wall-clock timeout, enforced
with short Docker status requests rather than a long-lived proxy connection. This is
an operational mitigation for observed provider latency, not a derived maximum
deadline. Research can make two attempts for Thesis, Strategy, and Selector, plus another Strategy
repair call with its own response-repair budget. Each validation candidate can make two
primary attempts and a tool-free fallback for its concurrent investigators,
followed by two verdict attempts. The two validation candidates run sequentially. For the
OpenAI-compatible backend, a single model request has a 60-second timeout and
SDK retries of its own. The allowed stage path can therefore exceed the global
container deadline before data acquisition and deterministic execution are
included. The default Antigravity path has no explicit per-call timeout in this
adapter.

**Code context:**

- The 1,800-second default is
  [`DEFAULT_SANDBOX_TIMEOUT_SECONDS`](../../agent_runtime/constants.py#L74-L88)
  and is enforced by
  [`run_in_sandbox()`](../../agent_runtime/sandbox_runner.py#L92-L109).
- Agent response repair is implemented by
  [`run_agent_with_response_model()`](../../agent_runtime/workflow/agents.py#L69-L118).
- OpenAI-compatible timeout and SDK retries are configured in
  [`OpenAIBackend.__init__()`](../../agent_runtime/workflow/backends/openai_backend.py#L98-L108).
- Investigator fallback is in
  [`_run_tool_free_investigator_fallback()`](../../agent_runtime/workflow/validation/team.py#L476-L537).
- Validation candidates are sequential in
  [`run_validation_campaign()`](../../agent_runtime/workflow/research/results.py#L87-L121).

**Required direction:** assign explicit deadlines to each stage, derive the job
deadline from the maximum permitted path, and reserve time for result
persistence and cancellation. Record timeout type and stage. A global deadline
must not be shorter than the sum of permitted sequential stage budgets.

**Done when:** a deterministic timing test covers the maximum retry path without
crossing the job deadline, and a deliberately hung model call is cancelled and
reported at its owning stage without losing prior checkpoints.

### RT-R04 — Unsafe `fork` boundary for strategy execution

**Failure scenario:** a signal subprocess is forked while another thread or
library holds a lock.

**Current behavior:** signal execution chooses the `fork` multiprocessing
context on Unix. Research discovery explicitly runs its synchronous runner via
`asyncio.to_thread()`, and agent/network libraries can also leave the process
multithreaded. Forking such a process can inherit locked state and deadlock. The
2026-08-30 offline test run emitted 535 Python warnings that this pattern may
deadlock. A deadlocked signal worker is eventually classified as a strategy
timeout, which can look like bad research rather than a system fault.

**Code context:**

- [`_multiprocessing_context()`](../../agent_runtime/backtest/sandbox.py#L355-L361)
  explicitly prefers `fork`.
- [`execute_signal_function()`](../../agent_runtime/backtest/sandbox.py#L165-L226)
  starts one child process and applies a two-second timeout.
- [`_run_discovery_with_traces()`](../../agent_runtime/workflow/research/workflow.py#L292-L316)
  invokes the discovery runner from a worker thread.
- Signal safety tests live in
  [`test_backtest_engine.py`](../../agent_runtime/tests/test_backtest_engine.py#L455-L488)
  and preflight tests in
  [`test_research_preflight.py`](../../agent_runtime/tests/test_research_preflight.py#L181-L312),
  but neither proves safe process startup under concurrent runtime load.

**Required direction:** use `spawn` or `forkserver`, or move signal execution to
a prestarted isolated worker service. Distinguish worker startup/deadlock errors
from deterministic strategy errors.

**Done when:** concurrent stress tests execute many signals without fork
warnings, hangs, leaked children, or misclassification as research failure.

### RT-R05 — Submission and job-state transitions are not atomic or leased

**Failure scenario:** event submission fails after the job record is created, an
event is delivered twice, or two workers update the same record.

**Current behavior:** `POST /jobs` saves `QUEUED` and then sends an event in two
independent operations. A send failure can leave an orphaned queued job. The
worker performs read-modify-save updates without a lease, compare-and-set, or
attempt identity, and the Redis store overwrites the complete JSON record.
Repeated execution also does not clear a stale `error` before success or a stale
`result` before failure, so contradictory states are representable.

**Code context:**

- The non-atomic save/send sequence is in
  [`submit_job()`](../../agent_runtime/api/job_submission/routes.py#L31-L40).
- State transitions are in
  [`execute_job()`](../../agent_runtime/inngest_function/agent_workflow.py#L47-L78).
- [`JobRecord`](../../agent_runtime/models.py#L179-L203) has no status/result/error
  consistency validator or attempt/lease fields.
- [`RedisJobStore.save()`](../../agent_runtime/store/redis_store.py#L46-L52)
  is an unconditional last-write-wins `SET`.

**Required direction:** use an outbox or idempotent event key for submission;
claim work with a lease and attempt ID; update state with compare-and-set; and
validate legal state transitions. Clear or version prior result/error fields
explicitly.

**Done when:** duplicate delivery, event-send failure, worker expiry, and two
concurrent claim attempts all produce one execution and one internally
consistent terminal record.

### RT-R06 — Evidence provenance and cutoff are not trusted boundaries

**Failure scenario:** a caller labels revised, later-published, or future-known
data with an old `observation_end_date`, or embeds later dates inside the free
form evidence payload.

**Current behavior:** Research validates evidence ID completeness and compares
the caller-supplied `observation_end_date` to the derived cutoff. The JSON-safe
`data` object has no source, retrieval time, publication time, revision/vintage,
or checksum contract, and its contents are not semantically checked for dates.
The competition Full Flow intentionally disables the cutoff entirely.

**Code context:**

- [`ResearchEvidence` and `ResearchTeamInput`](../../agent_runtime/workflow/research/models.py#L123-L182)
  define the current trust surface.
- [`validate_research_input()`](../../agent_runtime/workflow/research/specification.py#L72-L87)
  performs only the declared observation-date cutoff check.
- [`_run_full_workflow()`](../../agent_runtime/workflow/base.py#L95-L120)
  creates run-date evidence and disables cutoff enforcement.
- Existing ID/date validation tests are in
  [`test_research_models.py`](../../agent_runtime/tests/test_research_models.py#L191-L245).

**Required direction:** make a trusted ingestion/Evidence Store service own
source identity, request parameters, retrieval time, observation period,
publication time, revision vintage, and content hash. Research should receive a
reference to immutable stored evidence rather than trust caller-authored dates.

**Done when:** a revised macro observation, a payload containing post-cutoff
facts, and a caller-forged date are rejected or explicitly labeled non-point-in-
time before Thesis Research begins.

### RT-R07 — Market snapshots and audit artifacts are not durably retained

**Failure scenario:** Yahoo later revises historical bars, a package upgrade
normalizes them differently, or an operator needs to audit a campaign after its
Redis TTL expires.

**Current behavior:** campaign results retain provider metadata, coverage, and a
hash but not the normalized raw bars used by discovery and validation. A later
fetch can show a different hash but cannot reproduce the original experiment.
Job records and trace streams expire after 24 hours.

**Code context:**

- Discovery converts a snapshot to metadata in
  [`_snapshot_metadata()`](../../agent_runtime/workflow/research/experiment.py#L527-L536).
- [`MarketDataSnapshot`](../../agent_runtime/backtest/data.py#L80-L132) contains
  the bars in memory, while persisted result models retain
  [`MarketDataSnapshotMetadata`](../../agent_runtime/workflow/validation/models.py#L288-L299).
- Job and trace TTLs are defined in
  [`constants.py`](../../agent_runtime/constants.py#L56-L63).
- Redis refreshes the expiring record in
  [`RedisJobStore.save()`](../../agent_runtime/store/redis_store.py#L46-L52).

**Required direction:** store normalized snapshots in immutable,
content-addressed object storage keyed by `data_hash`; persist campaign artifacts
and provenance in a durable database; define retention and migration policies.
If provider terms prevent bar retention, use a provider/licence that supports
audit replay or explicitly downgrade the reproducibility guarantee.

**Done when:** an old campaign can be replayed byte-for-byte with network access
disabled and remains auditable beyond operational Redis/trace retention.

### RT-R08 — Market-data coverage is too permissive

**Failure scenario:** an IPO, delisted symbol, ticker change, provider gap, or
short history supplies only part of the eight-year discovery window.

**Current behavior:** acquisition accepts a symbol when it has any in-window
bar. Coverage records actual dates and counts but does not enforce a minimum
coverage ratio, continuous subperiod coverage, benchmark alignment, or a
point-in-time universe. The engine can warn about absent symbols and continue,
allowing parameter configurations to be measured on different effective
histories.

**Resolved symbol-boundary subcase (2026-08-30):** Research now owns one
request benchmark (default `SPY`) and resolves all Yahoo Finance aliases and
provider syntax before preflight hashing. Strategy and repair responses cannot
replace that benchmark. This prevents syntactically valid broker aliases such
as `SPX` from reaching Yahoo Finance as an unresolvable ticker; `SPX` resolves
to `^GSPC`. It does not relax the coverage policy above: a canonical symbol
with no usable bars still fails discovery.

**Code context:**

- [`build_coverage()`](../../agent_runtime/backtest/data.py#L370-L398) sets
  `has_test_window_data=bool(in_window)`.
- Research acquisition checks only that flag in
  [`_validate_snapshot()`](../../agent_runtime/workflow/research/experiment.py#L262-L283).
- [`BacktestEngine._simulate()`](../../agent_runtime/backtest/engine.py#L184-L388)
  reports missing symbols as warnings.
- Acquisition coverage tests are concentrated in
  [`test_research_experiment.py`](../../agent_runtime/tests/test_research_experiment.py#L140-L230)
  and [`test_validation_experiment.py`](../../agent_runtime/tests/test_validation_experiment.py#L447-L517).

**Required direction:** freeze a coverage policy before acquisition: minimum
observations, allowed gap rate, required first/last coverage, subperiod presence,
benchmark alignment, and explicit treatment of corporate actions, ticker
changes, IPOs, and delistings. Use point-in-time membership where the thesis
depends on a universe rather than a fixed symbol list.

**Done when:** partial and uneven histories either fail with a typed coverage
reason or enter every comparison through a documented, deterministic alignment
policy.

### RT-R09 — Model artifacts and repairs have broad failure domains — resolved

**Resolution (2026-08-30):** the adaptive-v1 pipeline retains ordered thesis
and family status records, runs strategy research per thesis, preflights one
family at a time, and never includes accepted siblings in an item repair. A
single accepted thesis/family can now progress. Provider and transport failures
remain separately classified operational failures.

**Historical failure scenario:** one of two theses/families is malformed, or a repair of one
invalid family unintentionally changes a valid family.

**Previous behavior:** the Thesis Researcher had to return exactly two theses in one
object, and the Strategy Researcher must return exactly two families in one
object. Schema or reference failure in one item invalidates the complete
response. Preflight asks for a complete replacement Strategy result and freezes
the repaired response; runtime code does not enforce that already-valid families
remain unchanged. Exactly-two thesis cardinality also prevents a useful single
thesis from progressing.

**Code context:**

- [`ThesisResearchResult`](../../agent_runtime/workflow/research/models.py#L275-L306)
  enforces the all-or-nothing thesis response.
- [`StrategyResearchResult`](../../agent_runtime/workflow/research/models.py#L424-L437)
  couples both families.
- [`run_strategy_researcher()`](../../agent_runtime/workflow/research/team.py#L73-L144)
  requests a complete replacement during repair.
- [`run_strategy_preflight()`](../../agent_runtime/workflow/research/preflight.py#L144-L191)
  replaces the report with the complete repaired artifact.
- Repair tests are in
  [`test_research_preflight.py`](../../agent_runtime/tests/test_research_preflight.py#L321-L440)
  but do not require valid siblings to remain byte-identical.

**Implemented direction:** each thesis and family now has its own typed artifact and
status. Repair only the invalid item, or deterministically merge repaired items
with unchanged accepted siblings. Allow one defensible thesis/family to proceed
without asking a model to synthesize filler.

**Completed:** a malformed family can exhaust its repair budget while the valid
family proceeds unchanged and its hash is identical before and after the repair.

### RT-R10 — Model-only selection and verdict are hard dependencies

**Partial resolution (2026-08-30):** Research selection is now automatic when
one or two baselines are eligible and uses a persisted deterministic fallback
when the Selector is unavailable or invalid. Validation investigator and
verdict availability/recovery remain open work.

**Failure scenario:** the Selector or Verdict agent is unavailable or repeatedly
returns an invalid evidence reference after deterministic experiments have
completed.

**Current behavior:** eligibility and diagnostics are deterministic, but an
agent is still required to choose one candidate per eligible family. Exhausted
Selector repair fails the job. Validation investigators have a tool-free
fallback, but `asyncio.gather()` still aborts the validation candidate if one investigator
exhausts that fallback. Verdict synthesis has response repair but no
deterministic fallback, so its failure discards the completed experiment and
reports at the campaign boundary.

**Code context:**

- Deterministic family eligibility is in
  [`_eligible_candidates_by_family()`](../../agent_runtime/workflow/research/selection.py#L479-L492).
- The required Selector call is
  [`run_strategy_selector()`](../../agent_runtime/workflow/research/selection.py#L127-L167).
- Investigator fan-in is
  [`run_investigator_reviews()`](../../agent_runtime/workflow/validation/team.py#L287-L297).
- Verdict synthesis is
  [`synthesize_validation_verdict()`](../../agent_runtime/workflow/validation/team.py#L300-L342).
- Investigator fallback tests are in
  [`test_validation_team.py`](../../agent_runtime/tests/test_validation_team.py#L275-L365).

**Required direction:** use a deterministic, preregistered Selector tie-breaker,
with the agent optionally supplying narrative reasons. Persist the completed
Validation experiment before investigation. Permit per-investigator failure
artifacts. Use a deterministic verdict fallback only where policy can derive it
from the retained evidence; otherwise record a typed synthesis-system failure,
retain the experiment, and do not mislabel the outage as scientific
`INSUFFICIENT_EVIDENCE`.

**Done when:** Selector, one investigator, or Verdict model unavailability cannot
erase deterministic results, and repeated selection over identical discovery
evidence always chooses the same baseline.

### RT-R11 — Missing resource and transport admission limits

**Failure scenario:** a large evidence bundle, long strings, large universe, or
large validation result exceeds model context, process limits, memory, runtime,
Docker environment/log capacity, Redis value size, or frontend response limits.

**Current behavior:** report/evidence counts and payload sizes are mostly
unbounded; strategy universe and warmup have no useful upper bounds. The entire
job request is serialized into one environment variable. The complete campaign
is serialized into one base64 stdout line, then read from Docker logs into
memory and stored as one Redis JSON value.

**Code context:**

- Unbounded Research input collections are in
  [`ResearchTeamInput`](../../agent_runtime/workflow/research/models.py#L147-L182).
- Strategy universe and warmup fields are in
  [`StrategyFamilySpec`](../../agent_runtime/workflow/research/models.py#L323-L345).
- Request environment serialization is in
  [`run_in_sandbox()`](../../agent_runtime/sandbox_runner.py#L50-L79).
- Result base64 serialization is in
  [`workflow_runner.main()`](../../agent_runtime/workflow_runner.py#L22-L33),
  and log parsing is in
  [`sandbox_runner.py`](../../agent_runtime/sandbox_runner.py#L92-L150).

**Required direction:** enforce API byte limits, record/count/string limits,
model-token budgets, maximum universe/warmup/parameter counts, and an estimated
execution-cost budget before queueing. Move large inputs and outputs to object
storage and pass references through the worker boundary.

**Done when:** every accepted request has a deterministic upper bound on prompt
size, data rows, subprocess count, result size, and worst-case runtime; rejected
requests return a typed admission error before creating a worker.

### RT-R12 — Campaign ID does not identify one generated run

**Failure scenario:** identical typed input is submitted twice and nondeterministic
agents produce different theses, strategy code, family IDs, or parameter values.

**Current behavior:** `campaign_id` is a hash of only the input request. Generated
artifacts are not part of that ID, while discovery run IDs combine the shared
campaign ID with model-authored candidate IDs. Separate runs can therefore have
the same campaign and run IDs but different specification hashes and results.
Fresh per-job containers currently reduce cache collisions, but durable artifact
storage or cross-job observability would make the ambiguity material.

**Code context:**

- Input-only identity is built by
  [`build_research_campaign_id()`](../../agent_runtime/workflow/research/workflow.py#L174-L184).
- Candidate IDs are composed in
  [`build_discovery_experiment_spec()`](../../agent_runtime/workflow/research/workflow.py#L187-L216).
- Discovery run IDs are composed in
  [`_candidate_run_id()`](../../agent_runtime/workflow/research/experiment.py#L494-L516).
- Specification content has a separate canonical hash in
  [`DiscoveryExperimentSpec`](../../agent_runtime/workflow/research/models.py#L641-L719).

**Required direction:** separate `input_hash`, unique `campaign_run_id`, and
content-addressed artifact/spec hashes. Use the run ID for execution namespace
and the input hash only for deduplication or comparison. Never key generated
artifacts solely by model-authored IDs.

**Done when:** two runs of identical input have distinct run namespaces, retain
their shared input hash, and cannot overwrite or reuse results unless their full
frozen specification hash also matches.

### RT-R13 — Failure classification and observability are too shallow

**Failure scenario:** a job fails after emitting traces, but the operator needs
to determine the exact stage, attempt, retry policy, and retained artifact.

**Current behavior:** the worker stores one string containing the outer exception
type. A nonzero sandbox exit exposes only the last 500 stderr characters. Trace
events name stages but do not form a durable attempt/state record, and their
Redis stream expires after 24 hours. Expected evidence outcomes are typed, while
most system and model failures collapse into generic job failure.

**Code context:**

- Error flattening is in
  [`execute_job()`](../../agent_runtime/inngest_function/agent_workflow.py#L60-L70).
- Stderr truncation is in
  [`run_in_sandbox()`](../../agent_runtime/sandbox_runner.py#L92-L104).
- [`TraceEvent`](../../agent_runtime/models.py#L127-L139) has no stage attempt,
  retryability, correlation, or artifact fields.
- Trace retention is defined in
  [`constants.py`](../../agent_runtime/constants.py#L60-L63).

**Required direction:** persist structured `StageAttempt` records with stage,
artifact IDs, start/end timestamps, worker/run ID, error code, retryability,
attempt number, and bounded causal details. Keep human-readable traces as a view,
not the state machine or audit source.

**Done when:** every failed job can answer “what failed, on which attempt, is it
safe to retry, what completed work remains, and where is that artifact?” without
reading container logs.

### RT-R14 — Missing campaign-level recovery and chaos tests

**Failure scenario:** all unit contracts pass while orchestration loses work,
duplicates execution, overruns its deadline, or hangs at a process boundary.

**Current behavior:** the offline runtime suite has strong model, preflight,
experiment, selection, transport, and report unit coverage. On 2026-08-30 it
reported `234 passed, 1 skipped`. It does not currently prove a successful full
Research campaign through the real sandbox boundary, checkpoint recovery,
second-validation candidate failure retention, duplicate event handling, job leases, global
deadline compatibility, large-payload admission, or safe concurrent process
startup. The network smoke test is optional/skipped offline.

**Code and test context:**

- The current test map is documented in
  [Research Team: Code and Test Map](research-team.md#code-and-test-map).
- Campaign tests are in
  [`test_research_campaign.py`](../../agent_runtime/tests/test_research_campaign.py).
- Worker/store seam tests are in
  [`test_runtime_functions.py`](../../agent_runtime/tests/test_runtime_functions.py)
  and [`test_runtime_store.py`](../../agent_runtime/tests/test_runtime_store.py).
- Sandbox transport tests are in
  [`test_runtime_sandbox_runner.py`](../../agent_runtime/tests/test_runtime_sandbox_runner.py).
- The live provider smoke test is
  [`test_validation_network_smoke.py`](../../agent_runtime/tests/test_validation_network_smoke.py).

**Required direction:** add a fault-injection matrix covering every durable edge
and a small deterministic end-to-end fixture that executes the complete campaign
without live model or provider dependencies. Add scheduled live canaries for the
real model/provider/sandbox path.

**Done when:** CI proves resume, idempotency, partial-result retention, timeout,
cancellation, and duplicate-delivery behavior, while a monitored canary detects
external integration drift.

## Recommended Delivery Order

1. Implement durable artifacts and resumable stages (`RT-R01`), including one
   step per validation candidate.
2. Add idempotency, leases, legal state transitions, and real retry semantics
   (`RT-R02`, `RT-R05`).
3. Reconcile deadlines and replace the unsafe process boundary (`RT-R03`,
   `RT-R04`).
4. Persist trusted evidence and market snapshots with explicit coverage policy
   (`RT-R06`, `RT-R07`, `RT-R08`).
5. Finish the remaining model-availability recovery work (`RT-R10`).
6. Add admission limits, unambiguous identities, and structured stage attempts
   (`RT-R11`, `RT-R12`, `RT-R13`).
7. Gate each delivery slice with the recovery and chaos matrix (`RT-R14`).

## Suggested Execution and Outcome Model

Do not add system failures to `CampaignOutcome` as though they were research
conclusions. Keep two independent surfaces:

```text
Campaign execution
    QUEUED | RUNNING | RETRYING | PARTIALLY_COMPLETED | SUCCEEDED | FAILED_SYSTEM

Research result, when supported by retained artifacts
    INSUFFICIENT_RESEARCH_EVIDENCE
    DISCOVERY_INSUFFICIENT_EVIDENCE
    NO_ELIGIBLE_STRATEGIES
    independent validation-candidate verdicts
```

Each selected validation candidate should likewise have its own execution state and optional
validation result. This permits completed evidence to survive while a sibling is
retrying, without confusing operational failure with a scientific verdict.

## Verification Commands

Run the offline runtime suite:

```bash
uv run pytest -q agent_runtime/tests
```

Run documentation checks when available in the current branch, then always
inspect whitespace and links in the changed files:

```bash
git diff --check
```
