# Research Team Design

**Status: target architecture.**

> **Approved redesign:** The
> [Research-to-Validation implementation plan](research-validation-implementation-plan.md)
> supersedes this older target for future implementation. It removes the
> Research Critic, uses one sequential Strategy Researcher, tests six frozen
> configurations deterministically, and advances at most one finalist per
> strategy. The rest of this page documents the previous target until the code
> and maintained design guide are updated together.

The Research Team converts collected evidence into explicit investment theses
and testable strategy hypotheses. It operates before backtesting so observed
results cannot influence the initial strategy definition.

Its input is the original research question plus the validated, unchanged
`AnalystOutput` objects assembled by the Analyst Team's Research Planner. Each
finding contains a stable `evidence_id` and a claim. The input also contains the
decision-relevant data for every referenced ID. Full runtime provenance remains
in the Evidence Store and is resolved only when source quality or timing affects
the Research Critic's review.

## Agents

| Agent | Responsibility |
| --- | --- |
| Thesis Researcher | Synthesizes analyst evidence into candidate investment theses |
| Strategy Researcher | Converts supported theses into explicit trading strategies |
| Research Critic | Challenges assumptions, logic, data usage, and testability |
| Strategy Selector | Chooses the strongest strategies to advance to validation |

## Flow

```mermaid
sequenceDiagram
    participant RP as Analyst Research Planner
    participant TR as Thesis Researcher
    participant SR as Strategy Researcher
    participant RC as Research Critic
    participant SS as Strategy Selector
    participant ES as Evidence Store
    participant HS as Hypothesis Store

    RP->>TR: Question + validated analyst reports
    ES-->>TR: Decision-relevant data for referenced evidence IDs
    TR-->>SR: Candidate theses with evidence_id references
    SR-->>RC: Candidate strategies with thesis and evidence references
    RC->>ES: Resolve provenance when source quality or timing matters
    ES-->>RC: Tool result and provenance
    RC-->>SS: Critical reviews of candidate strategies
    SS->>HS: Selected frozen hypotheses with supporting_evidence IDs
```

There is no additional Research Team orchestrator in the minimal design. The
workflow routes `ResearchTeamInput` to the Thesis Researcher and then passes the
typed artifact from each stage to the next agent.

| Stage | Primary input | Output |
| --- | --- | --- |
| Thesis Researcher | Full `ResearchTeamInput` | Candidate theses citing supporting and conflicting evidence IDs |
| Strategy Researcher | Candidate theses and their referenced findings | Explicit candidate strategies |
| Research Critic | Candidate strategies, cited findings, and resolvable provenance | Critical reviews and rejection reasons |
| Strategy Selector | Candidate strategies and critical reviews | Selected frozen hypotheses for the Hypothesis Store |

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
    strategy_code
    warmup_trading_days
    max_positions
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
  "strategy_code": "def generate_signals(data, parameters): ...",
  "warmup_trading_days": 126,
  "max_positions": 50,
  "benchmark": "SPY",
  "supporting_evidence": [
    "market_01",
    "market_03"
  ]
}
```

The stored hypothesis is frozen before its experiment runs. Subsequent changes
create a new version rather than silently rewriting the tested hypothesis.

The Strategy Researcher must emit executable, parameterized
`generate_signals(data, parameters)` code alongside the strategy semantics.
The frozen hypothesis also declares its warmup requirement and maximum
positions. The Research Team does not select backtest dates: validation derives
the four complete calendar years preceding the persisted job `as_of_date`
before acquiring Yahoo Finance data or observing results.
