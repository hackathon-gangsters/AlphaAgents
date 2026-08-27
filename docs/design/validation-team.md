# Validation Team Design

**Status: target architecture.**

The Validation Team determines whether a selected hypothesis is supported by
empirical evidence. Experiment execution is deterministic; investigator agents
interpret the results from complementary perspectives.

One Validation Orchestrator owns all four validation subagents. It controls the
sequence of work and acts as the Research Judge after the subagents return.

## Team Flow

```mermaid
sequenceDiagram
    participant H as Hypothesis Store
    participant VO as Validation Orchestrator
    participant EP as Experiment Planner
    participant BT as run_validation_experiment
    participant PI as Performance Investigator
    participant RI as Risk Investigator
    participant RBI as Robustness Investigator
    participant DT as Deterministic Calculation Tools
    participant V as Validation Verdict
    participant RC as Report Compiler
    participant FR as Final Report

    H->>VO: Frozen hypothesis
    VO->>EP: Plan and run experiment
    EP->>BT: ExperimentSpec
    BT-->>EP: ValidationExperimentResult
    EP-->>VO: Frozen spec + complete result

    Note over PI,RBI: Domain-specific views of frozen core evidence
    par Performance review
        VO->>PI: Completed result
        PI->>DT: Optional performance calculation
        DT-->>PI: Derived evidence ref + preview
        PI-->>VO: Conclusions + evidence refs
    and Risk review
        VO->>RI: Completed result
        RI->>DT: Optional risk calculation
        DT-->>RI: Derived evidence ref + preview
        RI-->>VO: Conclusions + evidence refs
    and Robustness review
        VO->>RBI: Completed result
        RBI->>DT: Optional comparison calculation
        DT-->>RBI: Derived evidence ref + preview
        RBI-->>VO: Conclusions + evidence refs
    end

    VO->>VO: Synthesize evidence
    VO-->>V: Final verdict
    VO->>RC: Verdict + investigator reports
    RC->>RC: Validate refs and select views
    RC-->>FR: Conclusions + charts/cards/tables
```

The flow is intentionally simple:

1. The Validation Orchestrator sends the frozen hypothesis to the Experiment
   Planner.
2. The Experiment Planner creates the experiment specification and calls its
   deterministic `run_validation_experiment` tool.
3. The tool validates and freezes the specification, then runs the baseline,
   benchmark, planned robustness variants, and deterministic diagnostics.
4. The planner returns the frozen specification and complete experiment result
   to the orchestrator without deciding whether the hypothesis is supported.
5. The orchestrator delegates the completed result to the performance, risk,
   and robustness investigators in parallel.
6. An investigator may call its narrow deterministic tools to create append-only
   derived evidence over the completed result.
7. All three investigator reports return evidence-referenced conclusions to the
   orchestrator.
8. The orchestrator acts as the Research Judge and produces the verdict.
9. Deterministic report-compilation code validates the conclusion references
   and applies fixed chart, metric-card, or table mappings.

## Orchestrator and Subagents

| Component | Responsibility |
| --- | --- |
| Validation Orchestrator | Owns the four subagents, enforces their sequence, and produces the final verdict |
| Experiment Planner | Converts the frozen hypothesis into a precise specification and executes it with its deterministic tool |
| Performance Investigator | Determines where returns came from and whether they were consistent |
| Risk Investigator | Examines losses, drawdowns, and downside behavior |
| Robustness Investigator | Determines whether results survive reasonable changes in assumptions |

The intended registry makes the tool boundary explicit:

```python
VALIDATION_SUBAGENTS = [
    SubagentSpec(
        name="experiment_planner",
        description="Plans and executes a frozen validation experiment.",
        instructions=EXPERIMENT_PLANNER_INSTRUCTIONS,
        tools=(),
        custom_tools=(run_validation_experiment,),
    ),
    SubagentSpec(
        name="performance_investigator",
        description="Interprets performance and attribution results.",
        instructions=PERFORMANCE_INVESTIGATOR_INSTRUCTIONS,
        tools=(),
        custom_tools=(
            calculate_attribution,
            calculate_rolling_performance,
            calculate_concentration,
        ),
    ),
    SubagentSpec(
        name="risk_investigator",
        description="Interprets risk and drawdown results.",
        instructions=RISK_INVESTIGATOR_INSTRUCTIONS,
        tools=(),
        custom_tools=(
            calculate_drawdown_episodes,
            calculate_tail_metrics,
            calculate_worst_periods,
        ),
    ),
    SubagentSpec(
        name="robustness_investigator",
        description="Interprets robustness experiment results.",
        instructions=ROBUSTNESS_INVESTIGATOR_INSTRUCTIONS,
        tools=(),
        custom_tools=(
            compare_parameter_variants,
            compare_subperiods,
            compare_execution_assumptions,
        ),
    ),
]
```

## Experiment Tool Ownership

`run_validation_experiment` is deterministic code, not a fifth subagent. It is
a custom tool owned only by the Experiment Planner. The tool validates and
freezes the experiment specification before execution. It then runs the
baseline, benchmark, planned parameter variants, transaction-cost variants,
execution-delay variants, and subperiod tests. It also calculates a mandatory
core of standard performance, risk, and robustness evidence so every experiment
has a consistent minimum validation bundle. The planner does not decide whether
the hypothesis is supported.

```text
Experiment Planner
    -> create ExperimentSpec
    -> run_validation_experiment(ExperimentSpec)
    -> return Frozen ExperimentSpec + ValidationExperimentResult
```

## Market Data and Test Window

The Experiment Planner must specify an explicit test start date, test end date,
and date-selection rationale in every `ExperimentSpec`, together with the
universe, benchmark, daily interval, warmup requirement, and data-semantic Yahoo
Finance options. The Research Team provides the frozen hypothesis but does not
provide validation dates. Selecting and explaining a feasible test window is
the Experiment Planner's responsibility. The choice must be frozen before data
acquisition or result observation. The planner must not leave dates open-ended
or use an implicit period such as "maximum available."

`run_validation_experiment` fetches the union of the strategy universe and
benchmark through `yfinance` once. It normalizes and validates the response,
records provider provenance and per-symbol coverage, calculates a deterministic
hash of the normalized bars, and freezes the result as one job-local market-data
snapshot. The baseline, benchmark, all preregistered variants, subperiods, and
execution retries reuse that same snapshot. Investigators cannot fetch data.

The application contract treats the test start and end dates as inclusive. The
data adapter is responsible for converting the inclusive end date to
`yfinance`'s exclusive `end` argument and for fetching any declared warmup
history. Warmup observations may calculate signals but cannot create trades or
reported returns before the test start date.

Because Yahoo Finance can revise historical data, the snapshot metadata must
include the exact request, retrieval time, installed `yfinance` version,
coverage, warnings, and normalized-data hash. This guarantees consistent data
across one experiment and detects later revisions; exact replay after the job
has ended would require a separately persisted raw-data snapshot and is outside
the first implementation.

## Investigator Responsibilities, Context, and Tools

| Investigator | Core context received | Follow-up tools |
| --- | --- | --- |
| Performance | Experiment summary, performance metrics, and compact return-series summaries | Attribution, rolling performance, and concentration |
| Risk | Experiment summary, risk metrics, and compact drawdown summaries | Drawdown episodes, tail metrics, and worst periods |
| Robustness | Experiment summary plus preregistered variant and subperiod results | Parameter, subperiod, and execution-assumption comparisons |

The experiment always provides enough core evidence for a basic report. Tools
exist for targeted follow-up questions; an investigator does not need to call
every tool on every run. Built-in tools remain disabled with `tools=()`, so the
investigators cannot fetch new evidence or execute arbitrary code.

Every custom tool operates only on the frozen result for one `experiment_id`.
It may append a typed derived analysis to the investigator's evidence section,
but it cannot modify core evidence, create strategy variants, rerun a backtest,
or create a plot. Robustness tools compare only the variants already executed
by `run_validation_experiment`.

The current backend already implements parts of this design, including a
deterministic backtest engine and post-backtest attribution, drawdown, cost, and
time-stability diagnostics. See the [current backtesting](../backend/backtesting.md)
and [analysis](../backend/analysis.md) references for exact behavior and limits.

## Calculation and Tool Boundary

The financial mathematics belongs to ordinary deterministic post-backtest
functions, not directly to the agent-tool wrappers:

```python
# calculations.py
def compute_rolling_performance(
    returns: Series,
    window_days: int,
) -> RollingPerformanceAnalysis:
    ...
```

These functions accept typed data and return typed results. They do not know
about agents, prompts, evidence paths, or storage, and they can be unit tested
without an LLM.

The investigator-facing wrapper resolves the experiment, validates constrained
parameters, calls the calculation, appends the typed result, and returns a
compact reference:

```python
# tools.py, bound to one ValidationRunContext
def calculate_rolling_performance(
    experiment_id: str,
    window_days: Literal[21, 63, 126] = 63,
) -> ToolEvidenceResult:
    result = context.get_completed_experiment(experiment_id)
    analysis = compute_rolling_performance(
        result.baseline_returns,
        window_days,
    )
    evidence_ref = context.append_rolling_analysis(analysis)
    return ToolEvidenceResult(
        evidence_ref=evidence_ref,
        parameters={"window_days": window_days},
        summary=analysis.summary,
        preview=analysis.points[:5],
    )
```

The model never supplies raw return arrays or calculation code. Each tool:

- accepts `experiment_id` plus a small set of constrained parameters;
- reads only a completed frozen experiment;
- calls a shared pure calculation function;
- records the parameters used;
- appends rather than replaces derived evidence;
- returns an exact evidence reference plus a compact summary and preview;
- reuses the same deterministic result when called again with identical
  parameters; and
- never fetches data, runs a new backtest, writes narrative, or chooses a chart.

Recommended initial signatures are:

```python
# Performance
calculate_attribution(experiment_id, dimension="symbol")
calculate_rolling_performance(experiment_id, window_days=63)
calculate_concentration(experiment_id, top_n=5)

# Risk
calculate_drawdown_episodes(experiment_id, top_n=5)
calculate_tail_metrics(experiment_id, confidence=0.95)
calculate_worst_periods(experiment_id, window_days=21, top_n=5)

# Robustness: comparisons only, never new variants
compare_parameter_variants(experiment_id, metric="total_return_pct")
compare_subperiods(experiment_id, metric="sharpe_ratio")
compare_execution_assumptions(experiment_id, metric="total_return_pct")
```

Allowed dimensions, windows, confidence levels, metrics, and `top_n` ranges
must be validated by the wrappers. Keep these tools local to the Validation
Team rather than adding them to a global conversational tool registry.

## Validation Experiment Result

The experiment tool returns frozen run metadata, completed raw results for
deterministic follow-up calculations, and one canonical `ValidationEvidence`
object, but not a conclusion:

```python
ValidationExperimentResult:
    experiment_id
    hypothesis_id
    frozen_spec
    spec_hash
    data_snapshot  # request/provenance/coverage/hash; bars remain job-local
    completed_runs  # baseline, benchmark, and preregistered variants
    evidence
    warnings
    attempt_history
```

Core evidence fields are frozen after experiment execution. Investigator tools
may only append typed entries to the derived-analysis collections. Evidence is
divided by responsibility rather than placed in one unstructured metrics
dictionary:

```python
ValidationEvidence:
    experiment: ExperimentSummary
    performance: PerformanceEvidence
    risk: RiskEvidence
    robustness: RobustnessEvidence

PerformanceEvidence:
    metrics: PerformanceMetrics
    cumulative_returns: list[ReturnComparisonPoint]
    attribution_analyses: list[AttributionAnalysis]
    rolling_analyses: list[RollingPerformanceAnalysis]
    concentration_analyses: list[ConcentrationAnalysis]

PerformanceMetrics:
    total_return_pct
    benchmark_return_pct
    excess_return_pct
    cagr_pct
    sharpe_ratio
    win_rate_pct
    profit_factor
    number_of_trades

RiskEvidence:
    metrics: RiskMetrics
    drawdown_series: list[DrawdownPoint]
    drawdown_analyses: list[DrawdownEpisodeAnalysis]
    tail_analyses: list[TailAnalysis]
    worst_period_analyses: list[WorstPeriodAnalysis]

RiskMetrics:
    annualized_volatility_pct
    max_drawdown_pct
    sortino_ratio
    downside_deviation_pct
    worst_day_pct

RobustnessEvidence:
    variants: list[VariantResult]
    subperiods: list[SubperiodResult]
    execution_assumptions: list[ExecutionAssumptionResult]
    parameter_comparisons: list[VariantComparison]
    subperiod_comparisons: list[SubperiodComparison]
    execution_comparisons: list[ExecutionComparison]
```

The derived-analysis lists start empty. Each entry carries a deterministic
`analysis_id`, its parameters, and its source evidence paths. The exact fields
may grow as the deterministic experiment gains capabilities, but they should
remain explicit Pydantic models. Typed fields are preferred over a generic
dictionary because they validate required evidence, document units, and make
reference paths predictable.

```text
run_validation_experiment       Investigators
"What happened?"      →       "Why did it happen?"
                                "What could go wrong?"
                                "Does it survive other tests?"
```

## Context Separation

The workflow stores one complete `ValidationEvidence` object. Context separation
happens when the orchestrator constructs each investigator prompt; it does not
require separate stores:

```python
performance_context = {
    "experiment": evidence.experiment,
    "performance": compact(evidence.performance),
}

risk_context = {
    "experiment": evidence.experiment,
    "risk": compact(evidence.risk),
}

robustness_context = {
    "experiment": evidence.experiment,
    "robustness": compact(evidence.robustness),
}
```

`compact(...)` includes all relevant scalar metrics but summarizes long series
with their reference path, row count, period, key values, and a small preview.
The full series remains in `ValidationEvidence` for deterministic report
rendering. Investigators should not receive hundreds of daily observations when
a summary and representative points are sufficient.

When an investigator calls a tool, the wrapper returns the new derived evidence
reference, summary, and preview directly to that investigator. The complete
typed analysis is appended to `ValidationEvidence` for later reference
validation and rendering; it does not need to be copied into another
investigator's context.

Some overlap is acceptable. A deterministically calculated scalar may appear in
more than one compact context when two investigators need it. Context boundaries
keep responsibilities and prompt size clear; they do not require exclusive
ownership of every number.

For the first implementation, the frozen core and append-only derived evidence
live in memory for one workflow job and are serialized inside the final
`ValidationRunResult`. No evidence database, generic artifact registry, or
separate persistence service is required.

## Investigator Conclusions

Each investigator returns a concise report containing several conclusions. A
material conclusion must reference at least one exact field path in the
canonical evidence object:

```python
InvestigatorReport:
    investigator
    conclusions
    limitations

InvestigatorConclusion:
    conclusion_id
    text
    evidence_refs
```

Example:

```json
{
  "conclusion_id": "performance_01",
  "text": "The strategy outperformed the benchmark over the test period.",
  "evidence_refs": [
    "performance.metrics.total_return_pct",
    "performance.metrics.benchmark_return_pct",
    "performance.metrics.excess_return_pct",
    "performance.cumulative_returns"
  ]
}
```

The initial implementation should validate references against an allowlist of
known `ValidationEvidence` paths. Investigators should normally state the
interpretation without copying exact values into prose; the report renderer
resolves and displays the authoritative values beside the conclusion. A missing
or unknown path makes the report invalid and uses the investigator-report retry
policy.

Tool-produced references include their constrained parameters so repeated calls
remain deterministic and distinguishable:

```text
performance.attribution.by_symbol
performance.rolling.window_63
performance.concentration.top_5
risk.drawdown_episodes.top_5
risk.tail.confidence_95
risk.worst_periods.window_21.top_5
robustness.parameter_comparison.total_return_pct
robustness.subperiod_comparison.sharpe_ratio
robustness.execution_comparison.total_return_pct
```

Each investigator should normally return two to four conclusions. This provides
enough detail for the verdict while limiting the evidence surface presented in
the report.

## Automatic Evidence Visualization

`compile_validation_report` is deterministic code, not a subagent. It receives
the verdict, investigator reports, and full `ValidationEvidence` after
validation is complete. It resolves referenced paths through a fixed mapping:

| Evidence path | Presentation |
| --- | --- |
| `performance.metrics.*` | Metric card |
| `performance.cumulative_returns` | Strategy-versus-benchmark line chart |
| `performance.attribution.*` | Attribution bar chart or table |
| `performance.rolling.*` | Rolling-performance line chart |
| `performance.concentration.*` | Ranked concentration bars |
| `risk.metrics.*` | Metric card |
| `risk.drawdown_series` | Underwater area chart |
| `risk.drawdown_episodes.*` | Episode table |
| `risk.tail.*` | Tail-risk metric cards |
| `risk.worst_periods.*` | Ranked bars or compact table |
| `robustness.variants` | Variant-comparison bar chart |
| `robustness.subperiods` | Subperiod comparison table or bars |
| `robustness.parameter_comparison.*` | Comparison bars or heatmap |
| `robustness.subperiod_comparison.*` | Comparison bars or table |
| `robustness.execution_comparison.*` | Comparison bars |

The compiler resolves every unique evidence reference cited by an investigator
conclusion and renders it with this mapping. Repeated references are rendered
once and retain all citing `conclusion_id` values, together with the
`evidence_ref` and `experiment_id`, so the user can trace each view back to the
validated run. The compiler does not rank conclusions or select a standard
visual for an investigator.

The compiler only presents existing evidence. It cannot calculate new metrics,
alter evidence data, reinterpret the strategy, or influence the validation
verdict.

## MVP Implementation Order

For the repository-specific migration sequence, source-code reading order, and
acceptance criteria, see the
[Validation Team implementation plan](validation-team-implementation-plan.md).

Keep the existing backtest engine focused on calculation. It should continue to
return its typed result without knowing about investigator contexts, evidence
references, or report views. Build the first validation slice in this order:

1. Add the `ValidationEvidence` and investigator-report models.
2. Extract or reuse pure post-backtest calculations in `calculations.py` and
   cover them with deterministic unit tests.
3. Implement `run_validation_experiment` as an adapter that runs the existing
   backtest, benchmark, and preregistered variants, then fills the three evidence
   sections with mandatory core evidence.
4. Add a job-local `ValidationRunContext` and the constrained wrappers in
   `tools.py`; verify that identical calls reuse the same derived analysis.
5. Add the three `compact(...)` context builders and test that they omit full
   daily series while retaining exact reference paths.
6. Run the investigators and validate their conclusion references against the
   path allowlist.
7. Implement the fixed evidence-to-view mapping and render the compiled report.
8. Serialize the complete `ValidationRunResult` through the existing job result
   boundary.

A minimal module layout is sufficient:

```text
agent_runtime/workflow/validation/
    models.py
    experiment.py
    calculations.py
    tools.py
    contexts.py
    report.py
```

Do not add an evidence database, generic artifact registry, arbitrary Python
execution, or investigator-owned charting. Implement and test one narrow
calculation wrapper at a time.

## Confirmatory and Exploratory Boundaries

All strategy variants that can affect the validation verdict must be declared
in the frozen `ExperimentSpec` and executed by `run_validation_experiment`. The
Robustness Investigator may compare those completed variants in different ways,
but it cannot generate a new variant after seeing the results.

If an unplanned test materially constrains an investigator's interpretation,
the investigator records that gap as a limitation. Running any new test creates
a new experiment ID and is labelled exploratory; it cannot upgrade the verdict
of the original confirmatory experiment.

## Failure and Retry Policy

Retries are bounded so transient failures do not make the workflow brittle and
repeated attempts cannot silently tune the strategy to observed results.

| Stage | Retry behavior | Constraint |
| --- | --- | --- |
| Experiment planning | Allow the initial attempt plus two repair attempts when the `ExperimentSpec` fails schema or feasibility validation | The frozen hypothesis cannot change, and the planner cannot invent material details missing from it |
| Experiment execution | Allow the initial attempt plus two retries for transient infrastructure, data-access, or timeout failures | Every retry uses the same experiment ID and `spec_hash`; the frozen specification cannot change |
| Investigator calculation | Return a structured error for invalid parameters; retry a transient calculation failure once | The core result is unchanged; the investigator may continue with core evidence and record the missing analysis as a limitation |
| Investigator report | Retry an individual investigator once if it fails or returns an invalid report | Conclusions must reference allowed paths in the completed `ValidationEvidence`; the experiment is not rerun |

`run_validation_experiment` must be idempotent for an experiment ID and
`spec_hash`, and every attempt must be recorded in `attempt_history`. Validation
errors are returned to the planner before the specification is frozen. If a
valid plan genuinely requires information missing from the hypothesis, the
workflow returns the issue to the Research Team instead of guessing.

The test window is a planner-owned experiment setting rather than a missing
hypothesis detail. The planner may select it, but only before market data or
backtest results are observed, and it must preserve its rationale in the frozen
specification.

The orchestrator starts the investigators only after it receives a valid,
complete `ValidationExperimentResult`. If planning or execution still fails
after the retry budget is exhausted, it skips the investigators and returns
`INSUFFICIENT EVIDENCE` with the failure reason and attempt history.

## Validation Verdict

The Validation Orchestrator acts as the Research Judge after the Experiment
Planner and all three investigators have returned successfully. It does not
search for new evidence or modify the strategy. It evaluates the completed
experiment and returns one of four outcomes:

```text
SUPPORTED
MIXED
NOT SUPPORTED
INSUFFICIENT EVIDENCE
```

The verdict includes its reasoning, important limitations, and references to
the investigator conclusions and evidence it used. The verdict cannot cite an
unreferenced narrative claim.

## Final Report

The final report should present the complete research chain:

1. Research question
2. Executive summary
3. Key analyst findings
4. Investment thesis
5. Strategy tested
6. Backtest results
7. Performance analysis
8. Risk analysis
9. Robustness analysis
10. Research verdict
11. Limitations

Performance, risk, and robustness sections combine the investigators'
conclusions with automatically selected charts, metric cards, or tables for
their cited evidence. Repeated evidence paths are rendered once with links to
every conclusion that cited them.

The complete workflow result is intentionally self-contained:

```python
ValidationRunResult:
    experiment: ValidationExperimentResult
    investigator_reports: list[InvestigatorReport]
    verdict: ValidationVerdict
    report: CompiledValidationReport
```

Because `ValidationExperimentResult` already contains the canonical evidence,
the first implementation serializes this object with the job result instead of
building a separate evidence persistence layer.

Every conclusion should be traceable through:

```text
Source Data → Evidence → Thesis → Strategy → Experiment
            → Backtest Result → Core ValidationEvidence
            → Optional Deterministic Calculation → Derived Evidence Ref
            → Investigator Conclusion → Validation Verdict
            → Automatically Selected View → Final Report
```
