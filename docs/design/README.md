# Target Research Architecture

**Status: target architecture.** These pages describe the intended complete
multi-agent research organization. They are a design direction, not a claim
that every agent and data integration is implemented today.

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
    end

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
        ER[(Frozen Spec + Result)]
        PI[Performance Investigator]
        RI[Risk Investigator]
        RBI[Robustness Investigator]
        VV[Validation Verdict]
    end

    FR[Final Report]

    U --> RP
    RP --> MA
    RP --> SA
    RP --> NA
    RP --> MCA
    RP --> FA
    MA --> ES
    SA --> ES
    NA --> ES
    MCA --> ES
    FA --> ES
    ES --> TR --> SR --> RC --> SS --> HS
    HS --> VO --> EP --> BT --> ER
    ER --> PI
    ER --> RI
    ER --> RBI
    PI --> VV
    RI --> VV
    RBI --> VV
    VV --> FR
```

The Validation Orchestrator owns four subagents: the Experiment Planner and the
performance, risk, and robustness investigators. The Experiment Planner owns
the deterministic `run_validation_experiment` tool. It returns the frozen
experiment specification and result to the orchestrator, which delegates the
completed result to the three investigators and synthesizes their reports into
the final validation verdict. The diagram shows the resulting data flow without
drawing return arrows back into the same orchestrator node; the detailed team
design shows the delegate-and-return sequence.

## Team Documentation

| Team | Responsibility | Detailed design |
| --- | --- | --- |
| Analyst Team | Retrieve, calculate, and structure source evidence | [Analyst Team](analyst-team.md) |
| Research Team | Form theses and freeze testable strategy hypotheses | [Research Team](research-team.md) |
| Validation Team | Execute experiments and evaluate performance, risk, and robustness | [Validation Team](validation-team.md) |

## Shared Artifacts

Two stores create explicit boundaries between stages:

```text
Analyst Team
    ↓
Evidence Store
    ↓
Research Team
    ↓
Hypothesis Store
    ↓
Validation Team
    ↓
Final Report
```

The Evidence Store contains sourced findings rather than full agent
conversations. The Hypothesis Store contains strategies precise enough to test
without reinterpreting the original discussion.

## Architectural Principles

### Agents reason; tools calculate

Agents decide what to investigate and interpret the outputs. Deterministic code
handles returns, volatility, drawdowns, financial ratios, parameter sweeps, and
backtests.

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
