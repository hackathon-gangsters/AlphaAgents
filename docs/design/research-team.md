# Research Team

**Status: current runtime implementation.** The typed Research campaign is
implemented under `agent_runtime/workflow/research/` and routed by
`agent_runtime.workflow.base.run_workflow()`. It covers typed input validation,
Thesis and Strategy Researchers, strategy preflight, discovery, diagnostics,
family-baseline selection, sequential Validation Team runs, the final campaign
summary,
runtime transport, persistence, and lifecycle traces.

This page is the maintained implementation and design guide. The browser exposes
`/admin/research` for submitting direct typed Research campaigns and renders the
stored campaign result in the shared job detail view. The narrative Analyst
workflow does not yet produce the typed input automatically.

Known operational, provenance, fault-isolation, and recovery risks are tracked
in the [Research Team reliability backlog](research-team-reliability.md). That
page links every finding to its implementation and tests and should be updated
as reliability work lands.

The Research Team converts typed analyst evidence into two explicit investment
theses, two executable strategy families, and up to two frozen validation
baselines. It uses deterministic discovery experiments to choose a representative
parameter configuration from each strategy without reusing discovery results as
validation evidence.

## Input and Time Boundary

The implemented `ResearchJobRequest` contract accepts a typed
`ResearchTeamInput` directly because the durable Analyst workflow still returns
narrative `analyst_text`. Its `ResearchTeamInput` contains the research
question, unchanged analyst reports, and the decision-relevant data for every
cited evidence ID. It resolves every finding to exactly one evidence record and
rejects blank, duplicate, missing, and unreferenced IDs before later workflow
stages can invoke an agent.

Every evidence record declares `observation_end_date`. Implemented ordinary
code derives the research cutoff from `as_of_date` and rejects evidence observed
after that cutoff. With an `as_of_date` in 2026, the standard policy is:

```text
Discovery and research evidence: 2014-01-01 through 2021-12-31
Untouched validation:            2022-01-01 through 2025-12-31
```

The discovery and validation windows never overlap. The Strategy Researcher
cannot see discovery results, and no strategy may change after the discovery
specification is frozen.

The implementation defines immutable thesis, strategy-family, discovery,
selection, validation-candidate, and campaign-result artifacts; it provides
canonical family/specification hashes and four fixed two-year discovery
subperiods. The direct, tool-free Thesis Researcher receives all validated
research input, while the Strategy Researcher receives
the completed theses and only their cited evidence. Their outputs have one
typed repair budget and deterministic cross-boundary reference checks. A
data-free preflight boundary validates static source and literal
parameter use, dry-runs every configuration with sandbox limits and prefix
invariance checks, and freezes passing family hashes. The runtime exposes this
as `workflow_kind="research"` with a required `research_request` and returns a
`research_campaign` result envelope.

## Runtime Contract

`POST /jobs` accepts a `JobSpec` whose `workflow_kind` is `research` and whose
only typed request is:

```python
ResearchJobRequest:
    research_input: ResearchTeamInput
    as_of_date: date
    benchmark: str = "SPY"
```

The runtime owns the campaign benchmark: Full Flow and omitted direct requests
use tradable, dividend-adjusted `SPY`; direct callers may choose another Yahoo
symbol. Before a family is hashed or discovery data is acquired, deterministic
preflight canonicalizes supported broker aliases such as `SPX` to Yahoo's
`^GSPC`. Strategy-agent output cannot override the frozen request benchmark.

`ResearchTeamInput` contains `research_question`, `analyst_reports`, and
`evidence`. Every analyst finding names one evidence ID; each supplied evidence
record must be referenced, unique, JSON-safe, and observed no later than the
derived research cutoff. `message`, `history`, and selected skills do not define
the campaign.

The job result is schema version `1` with kind `research_campaign` and an
immutable `ResearchCampaignResult` payload. Sandbox encoding, Inngest
execution, Redis or in-memory persistence, API retrieval, and legacy Analyst
compatibility use the same `JobResultEnvelope` as the other workflows.

While a campaign runs, the trace also carries progressive stage artifacts.
Antigravity text chunks expose in-progress direct-agent output and are labeled
by response attempt; once a response or deterministic stage is accepted, the
runtime emits a compact, versioned artifact for the Thesis Researcher, Strategy
Researcher, preflight, discovery, selector, and Validation stages. These
artifacts make completed stage details inspectable before the whole campaign
finishes. They intentionally exclude large validation chart series, which
remain in the terminal campaign result.

## Agents

| Agent | Responsibility |
| --- | --- |
| Thesis Researcher | Produces two falsifiable theses with supporting and conflicting evidence IDs |
| Strategy Researcher | Produces one executable OHLCV strategy per thesis with low/base/high parameter sets |
| Strategy Selector | Chooses one eligible configuration per surviving strategy from deterministic discovery evidence |

There is no Research Critic, Selection Auditor, parallel Strategy Researcher,
or model-driven experiment planner. Ordinary workflow code sequences the three
agents and owns every retry, validation, date, calculation, and state transition.

## Deterministic Components

| Component | Responsibility |
| --- | --- |
| Input validator | Resolves evidence IDs and enforces the research cutoff |
| Strategy preflight | Canonicalizes Yahoo symbols, validates schemas, code, parameters, OHLCV access, dry-runs, and prefix invariance |
| Discovery specification builder | Freezes dates, six candidates, costs, delay, subperiods, and canonical hashes |
| Discovery runner | Executes all accepted configurations from one older-data snapshot |
| Eligibility and diagnostics | Calculates fixed gates, stability, execution sensitivity, and evidence paths |
| Campaign summary | Preserves independent validation verdicts without ranking or selecting a strategy |

## Flow

```mermaid
sequenceDiagram
    participant C as Typed API caller
    participant TR as Thesis Researcher
    participant SR as Strategy Researcher
    participant PF as Deterministic Preflight
    participant DR as Discovery Runner
    participant SS as Strategy Selector
    participant VC as Frozen ValidationCandidates
    participant VT as Validation Campaign

    C->>TR: Typed ResearchTeamInput at research cutoff
    TR-->>SR: Two theses with evidence and falsification criteria
    SR-->>PF: Two strategy families x low/base/high settings
    alt Deterministic preflight errors
        PF-->>SR: Exact errors for one pre-result repair
        SR-->>PF: Complete repaired strategy result
    end
    PF->>DR: Frozen discovery specification (up to six candidates)
    DR->>DR: Backtest older window, costs, delay, and four subperiods
    DR-->>SS: Eligible candidates + compact diagnostics + evidence paths
    SS->>VC: Up to two ValidationCandidates in family order
    VC->>VT: Frozen baselines + preregistered family variants
```

| Stage | Primary input | Output |
| --- | --- | --- |
| Thesis Researcher | Full validated `ResearchTeamInput` | Exactly two evidence-cited theses, or structured insufficient evidence |
| Strategy Researcher | Two theses and their referenced evidence | One strategy family per thesis, each with low/base/high parameter sets |
| Deterministic preflight | Two strategy families | Valid frozen families, with one bounded pre-result repair if needed |
| Discovery runner | Frozen candidates and older data window | Baseline, cost, delay, benchmark, and subperiod results for up to six candidates |
| Eligibility and diagnostics | Complete discovery results | Fixed eligibility failures and citable selection evidence |
| Strategy Selector | Compact eligible results and diagnostics | One baseline per eligible family, in frozen family order |
| Validation campaign | Up to two `ValidationCandidate` records | Independent validation runs and a deterministic campaign summary |

## Strategy Construction

Each thesis maps to one distinct strategy family. A family contains one fixed
signal/entry/exit mechanism and exactly three coherent parameter bundles:

- `low` — the shorter, looser, or less aggressive neighbor;
- `base` — the evidence-backed default; and
- `high` — the longer, stricter, or more aggressive neighbor.

All three bundles use identical parameter names. Changing a scalar value stays
inside the family; changing signal, entry, or exit logic creates a different
family. The Strategy Researcher must emit parameterized
`generate_signals(data, parameters)` code plus the strategy semantics, warmup,
explicit symbol universe, benchmark, position limit, and one compact
`limitations` list. That list carries assumptions and expected failure regimes
without creating separate overlapping fields.

The current engine calls strategy code separately for each symbol. Each call
receives one pandas DataFrame, not a mapping of ticker symbols to DataFrames,
and must return a same-length pandas Series (a boolean Series is preferred).
Although response JSON stores parameter metadata such as `value` and
`description`, strategy code receives flat scalar values through
`parameters["name"]`.
Code can use only `date`, `open`, `high`, `low`, `close`, `adj_close`, and
`volume`; `pd` and `np` are preloaded, so imports and `data.items()` ticker
loops are not allowed. Analyst news, sentiment, macro, and fundamental evidence
may motivate a thesis but is not an executable historical feature in this
version.

The Strategy Researcher prompt requires an internal self-check before returning
JSON, but the checklist is not persisted. Deterministic preflight statically
validates the source, checks declared parameters, dry-runs all configurations,
and verifies prefix invariance. Only exact preflight failures can trigger one
repair, and that repair occurs before any discovery data is acquired. Family
and discovery hashes are computed by runtime code, never supplied by the agent.

## Discovery and Selection

The standard discovery policy uses the eight complete calendar years immediately
before the four-year validation window. Every candidate uses the same normalized
snapshot and the same assumptions:

- 10 bps baseline round-trip cost;
- 20 bps cost stress;
- one additional trading-day delay stress;
- one benchmark; and
- four consecutive two-year subperiods.

A parameter configuration is eligible only when all required runs complete, it
has at least 20 completed baseline trades, its 20 bps cost-stress return remains
positive, and at least three of four subperiod Sharpe ratios are positive. A
family advances only when at least two of its three configurations are eligible.

Deterministic diagnostics flag subperiod concentration, neighbor disagreement,
cost and delay degradation, maximum drawdown, and insufficient activity. The
Strategy Selector receives those compact metrics and evidence paths, not raw
market or equity series. It chooses one representative per eligible family in
the frozen family order. It cannot alter a strategy, relax a gate, or select an
ineligible configuration.

Complete discovery backtest objects stay job-local while those metrics and
evidence paths are calculated. The durable campaign stores compact run
summaries, candidate failures, eligibility failures, and diagnostics rather
than duplicating dozens of equity, position, and trade series. Candidate
identity resolves through the frozen discovery specification.

## Validation Handoff

The campaign constructs up to two `ValidationCandidate` records in frozen family order:

```python
ValidationCandidate:
    hypothesis: FrozenHypothesis
    parameter_variants: tuple[ParameterVariantSpec, ...]
    discovery_lineage:
        campaign_id
        discovery_spec_hash
        family_id
        family_hash
        selected_candidate_id
```

The selected parameter set becomes the immutable validation baseline. Other
successfully executed settings from the same family become preregistered
sensitivity variants. Validation may compare those variants but may never swap
one into the baseline.

Each baseline runs through the existing Validation Team independently on the
untouched four-year window. The deterministic campaign summary preserves every
per-strategy verdict—`SUPPORTED`, `MIXED`, `NOT_SUPPORTED`, or
`INSUFFICIENT_EVIDENCE`—without ranking, selecting, or vetoing a strategy. A
completed campaign means all selected baselines were evaluated; it is not an
investment recommendation.

## Failure Rules

- Insufficient evidence for two defensible theses stops the campaign.
- A family that still fails preflight after one repair is rejected without a
  replacement; the other valid family may continue.
- Candidate execution failures are recorded and do not erase successful trials.
- Fewer than two eligible families yields fewer than two validation baselines; gates are
  never relaxed to fill a quota.
- No eligible family skips validation and sets outcome `NO_ELIGIBLE_FINALISTS`.
- Validation verdicts, including `NOT_SUPPORTED` and `INSUFFICIENT_EVIDENCE`,
  remain independent research conclusions and do not prevent campaign completion.

## Terminal Outcomes

`ResearchCampaignResult.outcome` is the campaign's only terminal status:

| Outcome | Meaning |
| --- | --- |
| `COMPLETED` | Every selected baseline completed validation; inspect each independent verdict in the summary |
| `INSUFFICIENT_RESEARCH_EVIDENCE` | Thesis research or deterministic strategy preflight could not produce a usable family |
| `DISCOVERY_INSUFFICIENT_EVIDENCE` | The shared discovery snapshot or campaign-level execution could not complete |
| `NO_ELIGIBLE_FINALISTS` | No family met the fixed discovery eligibility rules |

Candidate execution failures remain attached to their own trials. Invalid or
exhausted model responses fail the runtime job; expected evidence boundaries
return one of the typed outcomes above.

## Code and Test Map

| Area | Implementation | Primary tests |
| --- | --- | --- |
| Contracts, dates, hashes | `research/models.py`, `research/specification.py` | `test_research_models.py` |
| Thesis and Strategy agents | `research/team.py`, `research/prompts.py` | `test_research_team.py` |
| Strategy safety and repair | `research/preflight.py` | `test_research_preflight.py` |
| One-snapshot discovery | `research/experiment.py` | `test_research_experiment.py` |
| Diagnostics, selection, handoff | `research/selection.py` | `test_research_selection.py` |
| Validation campaign and summary | `research/results.py`, `research/workflow.py` | `test_research_campaign.py` |
| Routing and transport | `agent_runtime/models.py`, `workflow/base.py`, sandbox and workflow runners | `test_runtime_research_routing.py` plus runtime API, store, sandbox, and runner tests |

Run the offline runtime suite with:

```bash
uv run pytest -q agent_runtime/tests
```

## Current Integration Boundaries

- The narrative Analyst workflow returns `analyst_text`; callers must currently
  construct `ResearchTeamInput` themselves.
- Direct Validation jobs continue to accept `FrozenHypothesis` without going
  through a Research campaign and retain empty parameter variants by default.
- The frontend exposes `/admin/research` with typed evidence input and campaign
  rendering; it does not yet construct that input from the narrative Analyst
  workflow.
- Discovery and Validation persist normalized snapshot metadata and data hashes,
  not raw Yahoo bars for exact later replay.

See the [Research Team reliability backlog](research-team-reliability.md) for
the prioritized hardening work associated with these and other runtime
boundaries.
