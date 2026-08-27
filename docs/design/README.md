# Target Research Architecture

**Status: target architecture.** These pages describe the intended complete
multi-agent research organization. They are a design direction, not a claim
that every agent and data integration is implemented today.

**Implementation progress (2026-08-27):** Validation Team Phases 0–7 are
complete, and Phase 8's code and offline verification are in place pending a
live workflow-image smoke run. `agent_runtime` now has frozen hypothesis and
experiment-spec contracts, canonical specification hashing, an offline Antigravity custom-tool
contract spike, typed investigator-response parsing with one repair attempt,
and an `analyst`/`validation` workflow selector that defaults to `analyst`.
It also has a runtime-owned deterministic backtest package with immutable
engine and market-data contracts, a parameterized and look-ahead-guarded
strategy sandbox, normalized/hashable Yahoo snapshots, and an in-memory test
provider. It also has a planner-owned deterministic experiment runner that
acquires one snapshot for the baseline, benchmark, and all preregistered
variants, records provenance and attempts, caches idempotent results, and
returns immutable core performance, risk, and robustness evidence. It also has
job-local, append-only derived evidence with deterministic reuse IDs and nine
constrained calculations: attribution, rolling performance, concentration,
drawdown episodes, tail metrics, worst periods, and the three preregistered
variant comparisons. It now also creates separate compact performance, risk,
and robustness investigator contexts that retain scalar metrics and bounded
series summaries, and validates report references against role-specific,
experiment-bound core and registered derived evidence paths. It now has a
job-local Validation Team with a planner-only experiment tool, role-specific
investigator tools, concurrent compact-context reviews, one repair per invalid
investigator response, and a typed verdict constrained to investigator
conclusions and valid evidence paths. It also has a deterministic report
compiler that resolves every cited canonical evidence reference into one fixed,
traceable render view without adding calculations or changing investigator or
verdict text. Validation jobs now accept typed frozen hypotheses, return a
versioned result envelope containing the complete compiled report and canonical
evidence, and retain existing analyst text jobs. The workflow-image build pins
and verifies `yfinance`; the isolated sandbox network permits Yahoo HTTPS but
not Redis access, and validation traces include planning, acquisition, execution,
each investigator, verdict, and report completion. The detailed status and
handoff are in the
[Validation Team implementation plan](validation-team-implementation-plan.md).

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

    subgraph RT[Research Team]
        TR[Thesis Researcher]
        SR[Strategy Researcher]
        RC[Research Critic]
        SS[Strategy Selector]
    end

    HS[(Hypothesis Store)]

    subgraph VT[Validation Team]
        VO[Validation Orchestrator]
        EP[Experiment Planner]
        BT[[run_validation_experiment]]
        ER[(Frozen Spec + ValidationEvidence)]
        PI[Performance Investigator]
        RI[Risk Investigator]
        RBI[Robustness Investigator]
        VV[Validation Verdict]
        VRC[[compile_validation_report]]
    end

    FR[Final Report]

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
    RTI --> TR --> SR --> RC --> SS --> HS
    ES -.->|resolve evidence IDs| TR
    HS --> VO --> EP --> BT --> ER
    ER --> PI
    ER --> RI
    ER --> RBI
    PI --> VV
    RI --> VV
    RBI --> VV
    ER --> VRC
    VV --> VRC --> FR
```

The Validation Orchestrator owns four subagents: the Experiment Planner and the
performance, risk, and robustness investigators. The Experiment Planner owns
the deterministic `run_validation_experiment` tool. It returns the frozen
experiment specification and result to the orchestrator, which delegates the
completed result to the three investigators and synthesizes their reports into
the final validation verdict. The diagram shows the resulting data flow without
drawing return arrows back into the same orchestrator node; the detailed team
design shows the delegate-and-return sequence.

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
memory for validation and report rendering. Only the Experiment Planner can
execute a backtest, and verdict-affecting strategy variants must be frozen in
the experiment specification before execution.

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

Planning, execution, and investigator failures use bounded retries. Execution
retries are idempotent and always reuse the same frozen specification; exhausted
planning or execution retries produce `INSUFFICIENT EVIDENCE` rather than
launching investigators with incomplete results.

## Team Documentation

| Team | Responsibility | Detailed design |
| --- | --- | --- |
| Analyst Team | Retrieve, calculate, and structure source evidence | [Analyst Team](analyst-team.md) |
| Research Team | Form theses and freeze testable strategy hypotheses | [Research Team](research-team.md) |
| Validation Team | Execute experiments and evaluate performance, risk, and robustness | [Validation Team](validation-team.md) |

The file-by-file migration and delivery sequence for the Validation Team is in
the [Validation Team implementation plan](validation-team-implementation-plan.md).

## Shared Artifacts

Two stores create explicit boundaries between stages, while
`ResearchTeamInput` is the concrete cross-team message:

```text
Analyst subagents
    ↓ AnalystOutput reports
Research Planner
    ↓ validated ResearchTeamInput
Research Team          ← Evidence Store (lookup by evidence_id)
    ↓
Hypothesis Store
    ↓
Validation Team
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
Evidence Store and are resolved on demand rather than copied into the normal
research prompt. The Research Team cites evidence IDs when forming theses and
hypotheses. The Hypothesis Store contains strategies precise enough to test
without reinterpreting the original discussion.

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
    data
```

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

### Hypothesis before result

The strategy definition is frozen before the backtest. Results must not silently
change the hypothesis that produced them.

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
