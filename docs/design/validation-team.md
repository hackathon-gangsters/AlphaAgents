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
    participant V as Validation Verdict

    H->>VO: Frozen hypothesis
    VO->>EP: Plan and run experiment
    EP->>BT: ExperimentSpec
    BT-->>EP: BacktestResult
    EP-->>VO: Frozen spec + result

    par Performance review
        VO->>PI: Completed result
        PI-->>VO: Performance report
    and Risk review
        VO->>RI: Completed result
        RI-->>VO: Risk report
    and Robustness review
        VO->>RBI: Completed result
        RBI-->>VO: Robustness report
    end

    VO->>VO: Synthesize evidence
    VO-->>V: Final verdict
```

The flow is intentionally simple:

1. The Validation Orchestrator sends the frozen hypothesis to the Experiment
   Planner.
2. The Experiment Planner creates the experiment specification and calls its
   deterministic `run_validation_experiment` tool.
3. The planner returns the frozen specification and backtest result to the
   orchestrator.
4. The orchestrator delegates the completed result to the performance, risk,
   and robustness investigators.
5. All three investigator reports return to the orchestrator.
6. The orchestrator acts as the Research Judge and produces the verdict.

## Orchestrator and Subagents

| Component | Responsibility |
| --- | --- |
| Validation Orchestrator | Owns the four subagents, enforces their sequence, and produces the final verdict |
| Experiment Planner | Converts the frozen hypothesis into a precise specification and executes it with its deterministic tool |
| Performance Investigator | Determines where returns came from and whether they were consistent |
| Risk Investigator | Examines losses, drawdowns, and downside behavior |
| Robustness Investigator | Determines whether results survive reasonable changes in assumptions |

The intended registry is:

```python
VALIDATION_SUBAGENTS = [
    experiment_planner,
    performance_investigator,
    risk_investigator,
    robustness_investigator,
]
```

## Experiment Tool Ownership

`run_validation_experiment` is deterministic code, not a fifth subagent. It is
a custom tool owned only by the Experiment Planner. The tool validates and
freezes the experiment specification before running the backtest, then returns
the specification and result together. The planner does not decide whether the
hypothesis is supported.

```text
Experiment Planner
    -> create ExperimentSpec
    -> run_validation_experiment(ExperimentSpec)
    -> return Frozen ExperimentSpec + BacktestResult
```

## Investigator Tools

| Investigator | Tools |
| --- | --- |
| Performance | P&L attribution, contribution concentration, and rolling performance |
| Risk | Drawdown analysis, worst-period analysis, and tail-risk metrics |
| Robustness | Parameter sweeps, subperiod tests, and execution-delay tests |

The current backend already implements parts of this design, including a
deterministic backtest engine and post-backtest attribution, drawdown, cost, and
time-stability diagnostics. See the [current backtesting](../backend/backtesting.md)
and [analysis](../backend/analysis.md) references for exact behavior and limits.

## Backtest Result

The engine should produce data and metrics, not a conclusion:

```python
BacktestResult:
    experiment_id
    hypothesis_id
    equity_curve
    returns
    trades
    positions
    total_return
    annualized_return
    volatility
    sharpe_ratio
    max_drawdown
    win_rate
    benchmark_returns
    relative_performance
    parameters
    start_date
    end_date
```

```text
run_validation_experiment       Investigators
"What happened?"      →       "Why did it happen?"
                                "What could go wrong?"
                                "Does it survive other tests?"
```

## Validation Verdict

The Validation Orchestrator acts as the Research Judge after all four subagents
have returned. It does not search for new evidence or modify the strategy. It
evaluates the completed experiment and returns one of four outcomes:

```text
SUPPORTED
MIXED
NOT SUPPORTED
INSUFFICIENT EVIDENCE
```

The verdict includes its reasoning, important limitations, and references to
the investigator evidence it used.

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

Every conclusion should be traceable through:

```text
Source Data → Evidence → Thesis → Strategy → Experiment
            → Backtest Result → Validation → Conclusion
```
