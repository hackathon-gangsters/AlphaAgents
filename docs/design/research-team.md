# Research Team Design

**Status: target architecture.**

The Research Team converts collected evidence into explicit investment theses
and testable strategy hypotheses. It operates before backtesting so observed
results cannot influence the initial strategy definition.

Its input is the original research question plus the validated, unchanged
`AnalystOutput` objects assembled by the Analyst Team's Research Planner. Each
finding contains a stable `evidence_id`, a claim, and compact supporting data.
Source and time provenance remain resolvable through the job-local Evidence
Store rather than being repeated in the analyst-generated JSON.

## Agents

| Agent | Responsibility |
| --- | --- |
| Thesis Researcher | Synthesizes analyst evidence into candidate investment theses |
| Strategy Researcher | Converts supported theses into explicit trading strategies |
| Research Critic | Challenges assumptions, logic, data usage, and testability |
| Strategy Selector | Chooses the strongest strategies to advance to validation |

## Flow

```text
Research question + analyst reports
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

The Thesis Researcher, not the Analyst Team's Research Planner, decides which
findings are important and how evidence across domains fits together. It must
preserve relevant counterevidence and cite the `evidence_id` values supporting
each candidate thesis. When source quality or timing matters, the Research
Critic resolves the associated runtime provenance from the Evidence Store.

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
  "rationale": "Recent market evidence shows persistent intermediate-horizon momentum.",
  "universe": "S&P 500",
  "signal": "6-month return",
  "entry_rule": "Long top-decile momentum stocks",
  "rebalance_frequency": "monthly",
  "benchmark": "SPY",
  "supporting_evidence": [
    "market_01",
    "market_03"
  ]
}
```

The stored hypothesis is frozen before its experiment runs. Subsequent changes
create a new version rather than silently rewriting the tested hypothesis.

The Research Team does not select the backtest start or end date. Those dates
belong to the downstream Experiment Planner, which chooses and freezes a test
window before acquiring Yahoo Finance data or observing validation results.
The hypothesis supplies the investment horizon and strategy semantics needed
to justify that choice without prescribing the validation sample itself.
