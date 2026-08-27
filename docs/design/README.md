# Research Organization Architecture

**Status: mixed current and target architecture.** This directory describes the
intended complete multi-agent research organization. Each team page states
whether its behavior is implemented or still a design target; do not infer
implementation status from the top-level organization diagram alone.

The Validation Team is implemented under `agent_runtime/` and its page is the
maintained code and design guide. The Research Team has its Stage 1–3
foundation: immutable typed contracts, deterministic research/discovery date
policy, tool-free direct Thesis and Strategy Researchers, and data-free
deterministic strategy preflight in `agent_runtime/workflow/research/`. It has
no registered runtime workflow yet, so validation jobs still receive a typed
executable hypothesis directly. The Analyst Team page describes the larger
target roster; the durable runtime currently registers only its market,
news/sentiment, and fundamental roles. See [Validation Team](validation-team.md)
for the runtime flow, invariants, module map, tests, and extension points.

The approved [Research-to-Validation implementation plan](research-validation-implementation-plan.md)
defines the simplified target shown below: one Thesis Researcher, one Strategy
Researcher, deterministic discovery over six configurations, one Strategy
Selector, and up to two validation finalists. Stages after deterministic
strategy preflight remain target work; the Research workflow is not yet
runnable.

The current application already provides market-data exploration, strategy
generation, deterministic backtesting, and post-backtest analysis. The durable
runtime currently registers market, news/sentiment, and fundamental subagents. See the
[product guide](../product-guide.md), [backend architecture](../backend/architecture.md),
and [agent runtime](../agent-runtime.md) for implemented behavior.

## Goal

Alpha Agents should turn a natural-language investment idea into a traceable,
evidence-backed research conclusion. It follows the shape of a quantitative
research organization:

1. Analysts gather and structure evidence.
2. Researchers turn evidence into explicit hypotheses and strategies.
3. A validation team tests those strategies and judges what the results support.

The purpose is not merely to produce a trading rule. It is to preserve the
chain from source data to final conclusion.

## Team Structure

```mermaid
flowchart TB
    U[User Research Idea]

    subgraph AT[Analyst Team]
        RP[Research Planner]
        MA[Market Analyst]
        SA[Sentiment Analyst]
        NA[News Analyst]
        MCA[Macro Analyst]
        FA[Fundamental Analyst]
        AO[AnalystOutput reports]
    end

    RTI[ResearchTeamInput]
    ES[(Evidence Store)]

    subgraph RT[Research Team — target]
        TR[Thesis Researcher]
        SR[Strategy Researcher]
        PF[[deterministic preflight]]
        DR[[discovery backtests<br/>up to 6 configurations<br/>compact persisted summaries]]
        SS[Strategy Selector]
    end

    HS[(Up to 2 ValidationCandidates)]

    subgraph VT[Validation Team — implemented per finalist]
        VO[Validation Orchestrator]
        SB[[build_standard_experiment_spec]]
        BT[[run_validation_experiment]]
        ER[(Frozen Spec + ValidationEvidence)]
        PI[Performance Investigator]
        RI[Risk Investigator]
        RBI[Robustness Investigator]
        VV[Validation Verdict]
        VRC[[compile_validation_report]]
    end

    CG[[deterministic campaign gate — target]]
    FR[Research Campaign Result]

    U --> RP
    RP --> MA
    RP --> SA
    RP --> NA
    RP --> MCA
    RP --> FA
    MA --> AO
    SA --> AO
    NA --> AO
    MCA --> AO
    FA --> AO
    AO -->|planner validates and bundles| RTI
    AO -.->|runtime provenance| ES
    RTI --> TR --> SR --> PF --> DR --> SS --> HS
    PF -.->|one pre-result repair| SR
    ES -.->|resolve evidence IDs| TR
    HS -->|each frozen finalist| VO --> SB --> BT --> ER
    ER --> PI
    ER --> RI
    ER --> RBI
    PI --> VV
    RI --> VV
    RBI --> VV
    ER --> VRC
    VV --> VRC --> CG
    HS -.->|discovery order| CG
    CG --> FR
```

The Validation Orchestrator owns three subagents: the performance, risk, and
robustness investigators. Before delegating, ordinary Python code builds a
standard frozen experiment specification from the executable hypothesis and
the job's persisted `as_of_date`, then runs it deterministically. The
orchestrator delegates the completed result to the investigators and
synthesizes their reports into the final validation verdict.
The target campaign wrapper associates each compiled report with its finalist,
applies verdict labels to the discovery-stage order, and emits one terminal
outcome. It does not rank finalists by validation-period performance.

In the target Research workflow, the Thesis Researcher produces two theses and
one sequential Strategy Researcher produces one OHLCV strategy per thesis with
low/base/high parameter settings. Deterministic preflight freezes the accepted
candidates before a shared older-data snapshot is acquired. Discovery code
tests up to six configurations, applies fixed eligibility and stability
diagnostics, persists compact run summaries instead of full backtest series, and
gives compact evidence to the Strategy Selector. The Selector advances at most
one baseline per strategy; the other settings become preregistered validation
sensitivity checks rather than replacement baselines. Runtime code derives
campaign windows, hashes, eligibility, and the final outcome.

Within the Analyst Team, the Research Planner acts as a lightweight
orchestrator. It selects relevant analysts, validates their minimal
evidence-backed reports, retries a failed or malformed response once, and
bundles the unchanged reports for the Research Team. It does not synthesize a
thesis or strategy. Solid arrows in the diagram show agent artifacts; dotted
arrows show runtime evidence registration and lookup. The top-level diagram
collapses the individual return paths into one `AnalystOutput reports` node to
keep the cross-team boundary readable; the Analyst Team sequence diagram shows
the exact delegate-and-return behavior. Only analysts selected for the current
question run even though the diagram shows every available role.

The experiment tool produces one typed `ValidationEvidence` object with
`performance`, `risk`, and `robustness` sections. Each investigator receives a
compact projection of only its relevant section plus the shared experiment
summary. The core evidence is frozen, while narrow investigator tools may append
typed derived analyses such as attribution, rolling performance, drawdown
episodes, or variant comparisons. The complete evidence stays in workflow
memory for validation and report rendering. The standard specification fixes
the baseline, benchmark, cost and delay stresses, and subperiods before data is
acquired; investigators cannot execute or alter a backtest.

Investigators return a small set of conclusions backed by exact field paths
such as `performance.metrics.total_return_pct` or
`risk.drawdown_series`. They do not choose chart types or construct chart
specifications. After the Validation Orchestrator produces the verdict,
deterministic report-compilation code validates those paths and uses a fixed
mapping to turn every unique referenced evidence path into a chart, metric
card, or table. Repeated paths are rendered once and retain links to every
conclusion that cited them. This keeps the agents focused on interpretation
while giving the user a visual, traceable path from each conclusion to its
underlying numbers.

Execution and investigator failures use bounded retries. Execution retries are
idempotent and always reuse the same frozen specification; exhausted execution
retries produce `INSUFFICIENT EVIDENCE` rather than launching investigators
with incomplete results.

## Team Documentation

| Team | Status | Responsibility | Documentation |
| --- | --- | --- | --- |
| Analyst Team | Partially implemented | Retrieve, calculate, and structure source evidence | [Analyst Team](analyst-team.md) |
| Research Team | Partially implemented — Stages 1–3 contracts, date policy, typed agents, and preflight | Define typed inputs/artifacts and fixed campaign windows; form evidence-bound theses and strategy families; validate and freeze them before later stages test six discovery configurations and select up to two validation finalists | [Research Team](research-team.md) |
| Validation Team | Implemented in `agent_runtime` | Execute experiments and evaluate performance, risk, and robustness | [Validation Team](validation-team.md) |

## Shared Artifacts

Two stores create explicit boundaries between stages, while
`ResearchTeamInput` is the concrete cross-team message:

```text
Analyst subagents
    ↓ AnalystOutput reports
Research Planner
    ↓ validated ResearchTeamInput
Research Team          ← Evidence Store (lookup by evidence_id)
    ↓ 2 theses → 2 strategies × 3 parameter sets
Deterministic discovery on older data
    ↓ up to 2 frozen ValidationCandidates
Validation Team on untouched data
    ↓
Final Report
```

The Evidence Store contains tool results and runtime-owned provenance keyed by
stable `evidence_id` values rather than full agent conversations. Each analyst
returns only its name, evidence-backed findings, and limitations; a finding
contains only an `evidence_id` and claim. The Research Planner validates and
bundles those reports with the original question. The Thesis Researcher receives
only the decision-relevant data for each referenced ID alongside that bundle.
Full provenance, raw provider responses, and operational metadata remain in the
Evidence Store for audit and deterministic input validation rather than being
copied into the normal research prompt. The Research Team cites evidence IDs
when forming theses and hypotheses. The Hypothesis Store contains up to two
ordered validation candidates: each selected baseline, its preregistered family
variants, and the discovery lineage needed to reproduce the handoff.

The exact Analyst-to-Research payload is:

```python
ResearchTeamInput:
    research_question
    analyst_reports: list[AnalystOutput]
    evidence: list[ResearchEvidence]

AnalystOutput:
    analyst
    findings: list[EvidenceFinding]
    limitations

EvidenceFinding:
    evidence_id
    claim

ResearchEvidence:
    evidence_id
    observation_end_date
    data
```

`ResearchEvidence.observation_end_date` is the latest observation represented
by the evidence and must be on or before the derived research cutoff.
`ResearchEvidence.data` contains the values and measurement context needed to
evaluate the finding, such as symbol, metric, period, and result. It excludes
provider requests, retrieval timestamps, hashes, raw responses, and other
provenance retained by the Evidence Store. No agent conversation or
planner-written synthesis crosses this boundary.

## Architectural Principles

### Agents reason; tools calculate

Agents decide what to investigate and interpret the outputs. Deterministic code
handles returns, volatility, drawdowns, financial ratios, parameter sweeps, and
backtests. Shared calculation functions own the mathematics; narrow tool
wrappers let investigators select relevant follow-up analyses without accepting
raw data or arbitrary code from the model.

### Conclusions reference evidence; code chooses the view

Material conclusions contain field-level evidence references rather than
model-generated chart specifications. Deterministic report code resolves those
references through a small fixed mapping to charts, metric cards, or tables. A
visualization presents existing evidence; it never creates new evidence.

### Evidence before strategy

Candidate strategies are derived from collected evidence, not generated
directly from the initial prompt.

### Candidate set before discovery; hypothesis before validation

Both strategy families and all six parameter configurations are frozen before
discovery begins. Discovery results may choose a representative configuration
but may not create or edit one. The selected baseline is then frozen before the
untouched validation experiment and can never be replaced by a better-looking
validation variant.

### Structured handoffs

Teams communicate through schemas and stored artifacts, keeping ownership clear
and making claims traceable.

### Specialized agents

Each agent has a narrow responsibility, a limited tool set, structured inputs,
and a defined output. This makes the system easier to test and improve than one
unbounded general agent.

## Intended Technology

| Concern | Technology |
| --- | --- |
| Agent orchestration | Google Antigravity and Agent Development Kit (ADK) |
| Agent reasoning | Gemini |
| Numerical work | Python, pandas, and NumPy |
| Market and fundamentals | Yahoo Finance through `yfinance` |
| Macroeconomic data | FRED API |
| Sentiment | StockTwits and Reddit |
| Experiment execution | Deterministic Python backtest engine |
