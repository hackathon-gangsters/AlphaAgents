# Alpha Agents Documentation

The documentation distinguishes the implemented product from the target
multi-agent design. Code and tests are the source of truth for current behavior.

## Start Here

| Question | Read |
| --- | --- |
| What is Alpha Agents and what can I do with it now? | [Product guide](product-guide.md) |
| How does the current backend work? | [Backend architecture](backend/architecture.md) |
| How are durable Antigravity jobs executed? | [Agent runtime](agent-runtime.md) |
| How do the current and target research teams fit together? | [Research organization architecture](design/README.md) |
| How do I run and test the project? | [Operations](backend/operations.md) |

## Current Implementation Reference

The [`backend/`](backend/README.md) pages describe behavior implemented under
`alpha_agents/`:

- [API and streaming contracts](backend/api.md)
- [Conversation agent and session state](backend/agent.md)
- [Market-data layer](backend/data.md)
- [Strategy generation and backtesting](backend/backtesting.md)
- [Post-backtest analysis](backend/analysis.md)
- [Tool contracts](backend/tools.md)

## Team Design and Implementation Guides

The [`design/`](design/README.md) pages describe the research organization and
state the implementation status of each team:

- [Analyst Team](design/analyst-team.md)
- [Research Team](design/research-team.md)
- [Validation Team current implementation](design/validation-team.md)
- [Research-to-Validation implementation plan](design/research-validation-implementation-plan.md)

The Research Team currently has its Stage 1–2 typed contracts, deterministic
date policy, and direct typed Thesis and Strategy Researchers implemented; it
is not yet a submit-able runtime workflow.

## Status Convention

- **Current** means the behavior is implemented and should be kept aligned with
  code and tests.
- **Target architecture** means the design describes intended system boundaries
  and may include agents or data integrations that are not implemented yet.
