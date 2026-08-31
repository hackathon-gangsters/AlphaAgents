# Research Organization Architecture

**Status: mixed current and target architecture.** The typed Research and
Validation workflows are implemented in `agent_runtime/`. The complete typed
Analyst roster, Evidence Store, and automatic Analyst-to-Research handoff remain
target architecture. Each team page states its own exact boundary.

The Research Team implementation accepts a direct typed evidence bundle, runs
one Thesis Researcher and one Strategy Researcher, freezes up to six discovery
configurations, selects up to two family baselines, and sends them through the
existing Validation Team. A deterministic campaign summary preserves every
independent verdict. The
Validation Team also remains directly callable with a `FrozenHypothesis`.

The durable Analyst workflow currently registers market, news/sentiment, and
fundamental roles and returns an `analyst_bundle`. The competition-only Full
Flow route adapts that bundle into a `ResearchTeamInput`; the production-grade
Evidence Store and cutoff-safe automatic handoff remain target architecture.
The runtime admin frontend can submit direct Research campaigns and render their
campaign results. See
[Research Team](research-team.md), [Validation Team](validation-team.md), and
[Agent runtime](../agent-runtime.md) for current contracts, flows, and tests.
The [Research Team reliability backlog](research-team-reliability.md) records
known failure, recovery, provenance, and replay risks with direct code and test
references.

The current application already provides market-data exploration, strategy
generation, deterministic backtesting, and post-backtest analysis. The durable
runtime currently registers market, news/sentiment, and fundamental subagents. See the
[product guide](../product-guide.md), [backend architecture](../backend/architecture.md),
and [agent runtime](../agent-runtime.md) for implemented behavior.

## Running an Implemented Team

After starting the full Docker environment with `make stack`, open the admin
route for the boundary you want to exercise:

| Goal | Browser route | What runs |
| --- | --- | --- |
| Run a full Research campaign | `http://localhost:3000/admin/research` | Research Team, followed by independent Validation Team runs for up to two selected finalists |
| Test the competition full flow | `http://localhost:3000/admin/full-flow` | Analyst Team, then the direct Research and Validation campaign in one job; cutoff enforcement is intentionally disabled |
| Validate one frozen strategy directly | `http://localhost:3000/admin/validation` | Validation Team only |
| Try the standalone Analyst workflow | `http://localhost:3000/admin/chat` | Implemented analyst orchestration without Research or Validation |

The remembered `admin/research` value is a browser path, not a shell command or
Make target. The Research form includes example typed reports and evidence; its
evidence dates must not exceed the cutoff derived from the selected as-of date.
Submitting a form opens the shared job detail view for status, lifecycle traces,
and the final result. Live jobs require `GEMINI_API_KEY`; Research and Validation
may also fetch historical prices from Yahoo Finance.

### Competition full-flow shortcut

`/admin/full-flow` is intentionally a lightweight orchestration demo. It turns
the current Analyst bundle's claims into dated Research evidence, using the run
date, then bypasses Research's evidence-cutoff validation. This means the run
can contain forward-looking information and is not an audit-grade research
result. Future production work should replace this adapter with a durable
Evidence Store and restore cutoff enforcement without changing the team order.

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

    subgraph AT[Analyst Team — target typed handoff]
        direction TB
        RP[Research Planner]
        MA[Market Analyst]
        SA[Sentiment Analyst]
        NA[News Analyst]
        MCA[Macro Analyst]
        FA[Fundamental Analyst]
        AO[Validated AnalystOutput reports]
        RP --> MA & SA & NA & MCA & FA
        MA & SA & NA & MCA & FA --> AO
    end

    RTI[ResearchTeamInput<br/>question + reports + dated evidence]

    subgraph RT[Research Team — implemented]
        direction TB
        TR[Thesis Researcher]
        SR[Strategy Researcher]
        PF[[deterministic preflight]]
        DR[[discovery backtests<br/>up to 6 configurations<br/>compact persisted summaries]]
        SS[Strategy Selector]
        TR --> SR --> PF --> DR --> SS
    end

    VC[Up to 2 frozen family baselines]

    subgraph VT[Validation Team — implemented per family baseline]
        direction TB
        VO[Validation Orchestrator]
        SB[[build standard experiment spec]]
        BT[[run validation experiment]]
        ER[(Frozen Spec + ValidationEvidence)]
        PI[Performance Investigator]
        RI[Risk Investigator]
        RBI[Robustness Investigator]
        VV[Validation Verdict]
        VRC[[compile validation report]]
        VO --> SB --> BT --> ER
        ER --> PI & RI & RBI
        PI & RI & RBI --> VV
        VV --> VRC
    end

    CS[[deterministic campaign summary]]
    FR[Research Campaign Result]

    U --> RP
    AO --> RTI --> TR
    SS --> VC --> VO
    VRC --> CS --> FR
```

The diagram is intentionally mostly linear and shows durable artifacts moving
forward through the system. It retains fan-out only where agents actually run
in parallel, while bounded repairs and metadata registration stay collapsed
into the owning stage so those control paths do not obscure the main
architecture.

Within the Analyst Team, the Research Planner chooses only the analysts relevant
to the question. The parallel branches show the available market, sentiment,
news, macro, and fundamental roles; unselected roles do not run. Their reports
join at one validation-and-bundling boundary, where the planner preserves the
reports without writing a thesis or strategy. The target Evidence Store retains
tool provenance by `evidence_id`, but it is not shown as a separate pipeline hop
because current Research jobs receive the required dated evidence inside
`ResearchTeamInput`.

In the Research workflow, the Thesis Researcher produces two theses and a
single Strategy Researcher produces one OHLCV strategy per thesis with
low/base/high parameter settings. Deterministic preflight freezes the accepted
candidates before a shared older-data snapshot is acquired. Discovery code
tests up to six configurations, applies fixed eligibility and stability
diagnostics, persists compact run summaries instead of full backtest series, and
gives compact evidence to the Strategy Selector. The Selector advances at most
one baseline per strategy; the other settings become preregistered validation
sensitivity checks rather than replacement baselines. Runtime code derives
campaign windows, hashes, eligibility, and the final outcome.

Preflight can return deterministic errors to the same Strategy Researcher once,
but only before discovery data is acquired. That bounded repair is described in
the [Research Team guide](research-team.md) instead of drawn as a backward arrow.

For each family baseline, ordinary Python builds the standard frozen experiment and
runs it before any investigator is invoked. The Validation Orchestrator then
runs the performance, risk, and robustness investigators concurrently. Their
three reports join at the Validation Verdict. The campaign runs no more than two
family baselines sequentially in their frozen family order. The final summary
preserves every independent verdict and never ranks, selects, or replaces a
strategy using validation-period performance.

The experiment tool produces one typed `ValidationEvidence` object with
`performance`, `risk`, and `robustness` sections. Each investigator receives a
compact projection of only its relevant section plus the shared experiment
summary. The core evidence is frozen, while narrow investigator tools may append
typed derived analyses such as attribution, rolling performance, drawdown
episodes, or variant comparisons. The complete evidence stays in workflow
memory for validation and report rendering. The standard specification fixes
the baseline, benchmark, 10/20-bps fee assumptions, lagged daily-OHLCV
spread/impact model, 2× liquidity stress, delay stress, and subperiods before
data is acquired; investigators cannot execute or alter a backtest. The model
is a reproducible daily-bar proxy: it rejects orders above 10% of lagged ADV
and does not model borrow availability or borrow costs because Validation is
long only.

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

| Team            | Status                         | Responsibility                                                                                                                                                          | Documentation                         |
| --------------- | ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------- |
| Event Detector  | Proposed                       | Watch market conditions and new information; route detected events into a campaign without a user prompt | [Event Detector](event-detector.md) |
| Analyst Team    | Partially implemented          | Retrieve, calculate, and structure source evidence                                                                                                                      | [Analyst Team](analyst-team.md)       |
| Research Team   | Implemented in `agent_runtime` | Validate typed evidence; form and preflight theses and strategy families; run bounded discovery; select and validate up to two family baselines; compile the final campaign summary | [Research Team](research-team.md)     |
| Validation Team | Implemented in `agent_runtime` | Execute experiments and evaluate performance, risk, and robustness                                                                                                      | [Validation Team](validation-team.md) |
| Frontend prototype | Competition UI target | Present a fixed, mock-driven workflow inspector before runtime wiring | [Frontend workflow prototype](frontend.md) |

## Shared Artifacts

`ResearchTeamInput` is the implemented cross-team message. The Evidence Store
described below is a target Analyst-integration service, not a separate service
used by the current direct Research job. Selected
`ValidationCandidate` records are embedded in the campaign result rather than
written to a generic Hypothesis Store:

```text
Analyst subagents (target automatic handoff)
    ↓ AnalystOutput reports
Research Planner
    ↓
Typed API caller today → validated ResearchTeamInput with embedded evidence
    ↓
Research Team
    ↓ 2 theses → 2 strategies × 3 parameter sets
Deterministic discovery on older data
    ↓ up to 2 frozen ValidationCandidates
Validation Team on untouched data
    ↓
Final Report
```

In the intended Analyst integration, the Evidence Store contains tool results
and runtime-owned provenance keyed by stable `evidence_id` values rather than
full agent conversations. Each analyst returns only its name, evidence-backed
findings, and limitations; a finding contains only an `evidence_id` and claim.
The current Research API caller must already provide the decision-relevant data
for every referenced ID alongside the unchanged reports. The Research Team
cites those evidence IDs when forming theses and hypotheses. Its campaign
result contains up to two validation candidates: each selected
baseline, its preregistered family variants, and the discovery lineage needed
to reproduce the handoff.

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
validation variant. Distinct strategy families remain independent conclusions;
the campaign does not choose a winner between them.

### Structured handoffs

Teams communicate through schemas and stored artifacts, keeping ownership clear
and making claims traceable.

### Specialized agents

Each agent has a narrow responsibility, a limited tool set, structured inputs,
and a defined output. This makes the system easier to test and improve than one
unbounded general agent.

## Intended Technology

| Concern                 | Technology                                         |
| ----------------------- | -------------------------------------------------- |
| Agent orchestration     | Google Antigravity and Agent Development Kit (ADK) |
| Agent reasoning         | Gemini                                             |
| Numerical work          | Python, pandas, and NumPy                          |
| Market and fundamentals | Yahoo Finance through `yfinance`                   |
| Macroeconomic data      | FRED API                                           |
| Sentiment               | StockTwits and Reddit                              |
| Experiment execution    | Deterministic Python backtest engine               |
