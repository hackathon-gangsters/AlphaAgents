# Research Team Design

**Status: target architecture.**

The Research Team converts collected evidence into explicit investment theses
and testable strategy hypotheses. It operates before backtesting so observed
results cannot influence the initial strategy definition.

## Agents

| Agent | Responsibility |
| --- | --- |
| Thesis Researcher | Synthesizes analyst evidence into candidate investment theses |
| Strategy Researcher | Converts supported theses into explicit trading strategies |
| Research Critic | Challenges assumptions, logic, data usage, and testability |
| Strategy Selector | Chooses the strongest strategies to advance to validation |

## Flow

```text
Evidence
   ↓
Candidate Thesis
   ↓
Candidate Strategies
   ↓
Critical Review
   ↓
Selected Hypotheses
```

The Research Critic should reject strategies that are ambiguous, unsupported,
not reproducible with available data, or vulnerable to obvious look-ahead and
selection biases. The Strategy Selector records why a strategy advances or is
discarded.

## Hypothesis Store

A selected hypothesis must contain enough detail for the Validation Team to
build an experiment without reading the original conversation:

```python
Hypothesis:
    hypothesis_id
    thesis
    rationale
    universe
    signal
    entry_rule
    exit_rule
    holding_period
    parameters
    benchmark
    supporting_evidence
```

Example:

```json
{
  "hypothesis_id": "H01",
  "thesis": "Strong price momentum persists over intermediate horizons.",
  "universe": "S&P 500",
  "signal": "6-month return",
  "entry_rule": "Long top-decile momentum stocks",
  "rebalance_frequency": "monthly",
  "benchmark": "SPY"
}
```

The stored hypothesis is frozen before its experiment runs. Subsequent changes
create a new version rather than silently rewriting the tested hypothesis.

The Research Team does not select the backtest start or end date. Those dates
belong to the downstream Experiment Planner, which chooses and freezes a test
window before acquiring Yahoo Finance data or observing validation results.
The hypothesis supplies the investment horizon and strategy semantics needed
to justify that choice without prescribing the validation sample itself.
