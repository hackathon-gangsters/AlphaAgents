# Alpha Agents Documentation

The documentation distinguishes implemented runtime behavior from the remaining
target Analyst-team handoff. Code and tests are the source of truth for current
behavior.

## Research Flow at a Glance

```mermaid
flowchart TB
    U[User Research Idea]

    subgraph AT[Analyst Team — target architecture]
        direction TB
        RP[Research Planner<br/>Analyst Orchestration]
        MA[Market Analyst]
        SA[Sentiment Analyst]
        NA[News Analyst]
        MCA[Macro Analyst]
        FA[Fundamental Analyst]
        RP -->|Selects relevant analysts| MA & SA & NA & MCA & FA
    end

    ES[(Evidence Store<br/>target architecture)]

    subgraph RT[Research Team — implemented]
        direction TB
        TR[Thesis Researcher]
        SR[Strategy Researcher]
        DB[Discovery Backtests]
        SS[Strategy Selector]
        TR --> SR --> DB --> SS
    end

    subgraph VT[Validation Team — implemented]
        direction TB
        VE[Validation Experiment]
        PI[Performance Investigator]
        RI[Risk Investigator]
        RBI[Robustness Investigator]
        VA[Validation Orchestrator<br/>Verdict Agent]
        VE --> PI & RI & RBI
        PI & RI & RBI --> VA
    end

    CS[Deterministic Campaign Summary]
    RCR[Research Campaign Result]

    U --> RP
    MA & SA & NA & MCA & FA --> ES
    ES -->|Target handoff| TR
    SS --> VE
    VA --> CS
    CS --> RCR
```

## Start Here

| Question                                                       | Read                                                                   |
| -------------------------------------------------------------- | ---------------------------------------------------------------------- |
| What is Alpha Agents and what can I do with it now?            | [Product guide](product-guide.md)                                      |
| How does the current backend work?                             | [Backend architecture](backend/architecture.md)                        |
| How are durable Antigravity jobs executed?                     | [Agent runtime](agent-runtime.md)                                      |
| How does the implemented Research-to-Validation campaign work? | [Research Team](design/research-team.md)                               |
| How does the runtime start research on its own, without a prompt? | [Event Detector](design/event-detector.md)                          |
| Which Research reliability risks and follow-ups are known?     | [Research reliability backlog](design/research-team-reliability.md)     |
| How do the implemented and target teams fit together?          | [Research organization architecture](design/README.md)                 |
| How do I run and test the project?                             | [Operations](backend/operations.md)                                    |

## Current Implementation Reference

The [`backend/`](backend/README.md) pages describe behavior implemented under
`alpha_agents/`:

- [API and streaming contracts](backend/api.md)
- [Conversation agent and session state](backend/agent.md)
- [Market-data layer](backend/data.md)
- [Strategy generation and backtesting](backend/backtesting.md)
- [Post-backtest analysis](backend/analysis.md)
- [Tool contracts](backend/tools.md)

## Team Architecture and Implementation Guides

The [`design/`](design/README.md) pages describe the research organization and
state the implementation status of each team:

- [Event Detector current implementation](design/event-detector.md) — watches
  for market and filing events and starts a full campaign from one, without a
  user prompt
- [Analyst Team](design/analyst-team.md)
- [Research Team current implementation](design/research-team.md)
- [Validation Team current implementation](design/validation-team.md)

The runtime accepts typed Research jobs and returns self-contained
`research_campaign` results after evidence validation, thesis and strategy
generation, deterministic discovery, finalist selection, and sequential
Validation Team runs. After `make stack`, the browser Research submission and
result UI is available at `http://localhost:3000/admin/research`. The typed
Analyst-to-Research handoff is not implemented as a production Evidence Store,
so callers normally supply typed analyst reports and dated evidence directly in
that form or through the runtime API. For the competition demo,
`http://localhost:3000/admin/full-flow` adapts the lightweight Analyst bundle
into a Research job and deliberately bypasses the evidence-date cutoff. It is
for demonstrating orchestration only, not leakage-safe research.

## Status Convention

- **Current** means the behavior is implemented and should be kept aligned with
  code and tests.
- **Target architecture** means the design describes intended system boundaries
  and may include agents or data integrations that are not implemented yet.
