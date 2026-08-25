# Validation Team Design

**Status: target architecture.**

The Validation Team determines whether a selected hypothesis is supported by
empirical evidence. Experiment execution is deterministic; investigator agents
interpret the results from complementary perspectives.

## Agents and Engine

| Component | Responsibility |
| --- | --- |
| Experiment Planner | Converts a hypothesis into a precise backtest specification |
| Backtest Engine | Deterministically executes the specification and records results |
| Performance Investigator | Determines where returns came from and whether they were consistent |
| Risk Investigator | Examines losses, drawdowns, and downside behavior |
| Robustness Investigator | Tests whether results survive reasonable changes in assumptions |
| Research Judge | Synthesizes the evidence and determines the final verdict |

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
Backtest Engine                 Investigators
"What happened?"      →        "Why did it happen?"
                                "What could go wrong?"
                                "Does it survive other tests?"
```

## Research Judge

The judge does not search for new evidence or modify the strategy. It evaluates
the completed experiment and returns one of four outcomes:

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
