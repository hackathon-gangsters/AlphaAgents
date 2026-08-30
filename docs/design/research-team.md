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

The Research Team converts typed analyst evidence into up to four explicit
investment theses, up to four executable strategy families, and up to two frozen
validation baselines. It is survivor-driven: a defensible thesis or executable
family continues even when a sibling is rejected, and no stage creates filler to
meet a quota.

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

`ResearchTeamInput` contains `research_question`, `analyst_reports`, and
`evidence`. Every analyst finding names one evidence ID; each supplied evidence
record must be referenced, unique, JSON-safe, and observed no later than the
derived research cutoff. `message`, `history`, and selected skills do not define
the campaign. `benchmark` is request- and runtime-owned rather than selected by
the Strategy Researcher. It defaults to `SPY` and is resolved to a canonical
Yahoo Finance symbol before the campaign ID, family hash, discovery
specification, or validation handoff are created.

The job result is schema version `1` with kind `research_campaign` and an
immutable `ResearchCampaignResult` payload. Sandbox encoding, Inngest
execution, Redis or in-memory persistence, API retrieval, and legacy Analyst
compatibility use the same `JobResultEnvelope` as the other workflows.

## Agents

| Agent | Responsibility |
| --- | --- |
| Thesis Researcher | Produces zero to four falsifiable theses with supporting and conflicting evidence IDs |
| Strategy Researcher | Produces zero to two executable OHLCV families per thesis, subject to a four-family campaign cap |
| Strategy Selector | Shortlists eligible fixed baselines only when more families survive than the validation budget |

There is no Research Critic, Selection Auditor, parallel Strategy Researcher,
or model-driven experiment planner. Ordinary workflow code sequences the three
agents and owns every retry, validation, date, calculation, and state transition.

## Deterministic Components

| Component | Responsibility |
| --- | --- |
| Input validator | Resolves evidence IDs and enforces the research cutoff |
| Strategy preflight | Validates schemas, code, parameters, OHLCV access, dry-runs, and prefix invariance |
| Discovery specification builder | Freezes dates, up to twelve baseline/sensitivity candidates, costs, delay, subperiods, and canonical hashes |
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
    TR-->>SR: Zero to four thesis records; accepted theses continue
    SR-->>PF: Up to four baseline-led strategy families
    alt Deterministic preflight errors
        PF-->>SR: Exact errors for one pre-result repair
        SR-->>PF: Complete repaired strategy result
    end
    PF->>DR: Frozen discovery specification (up to twelve candidates)
    DR->>DR: Backtest older window, costs, delay, and four subperiods
    DR-->>SS: Eligible candidates + compact diagnostics + evidence paths
    SS->>VC: Up to two ValidationCandidates in family order
    VC->>VT: Frozen baselines + preregistered family variants
```

| Stage | Primary input | Output |
| --- | --- | --- |
| Thesis Researcher | Full validated `ResearchTeamInput` | Zero to four evidence-cited thesis proposals; accepted theses continue alone |
| Strategy Researcher | One thesis and its referenced evidence | Zero to two baseline-led strategy families per thesis |
| Deterministic preflight | One proposed family | A frozen family or rejected record, with one bounded family repair if needed |
| Discovery runner | Frozen candidates and older data window | Baseline, cost, delay, benchmark, and subperiod results for up to twelve candidates |
| Eligibility and diagnostics | Complete discovery results | Fixed eligibility failures and citable selection evidence |
| Strategy Selector | Compact eligible results and diagnostics | All one/two eligible baselines, or exactly two from a larger set |
| Validation campaign | Up to two `ValidationCandidate` records | Independent validation runs and a deterministic campaign summary |

## Strategy Construction

Each family has one fixed signal/entry/exit mechanism, one required `baseline`
parameter bundle, and zero to two named sensitivity variants. Variants are
preregistered robustness evidence, not replacement baselines.

All three bundles use identical parameter names. Changing a scalar value stays
inside the family; changing signal, entry, or exit logic creates a different
family. The Strategy Researcher must emit parameterized
`generate_signals(data, parameters)` code plus the strategy semantics, warmup,
explicit symbol universe, position limit, and one compact
`limitations` list. That list carries assumptions and expected failure regimes
without creating separate overlapping fields.

The benchmark is supplied by the runtime for every family. Strategy output may
echo it for schema compatibility, but the runtime overwrites both initial and
repair responses with the request benchmark before preflight. Yahoo Finance
aliases and provider syntax are normalized before a family is frozen: for
example, `SPX`, `SPX500`, and `US500` resolve to `^GSPC`; futures and FX symbols
such as `GC=F` and `EURUSD=X` remain valid provider symbols. A missing canonical
benchmark remains an acquisition failure; the runner never substitutes a
post-freeze fallback.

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

A baseline is eligible only when all required runs complete, it has at least 20
completed trades, its 20 bps cost-stress return remains positive, and at least
three of four subperiod Sharpe ratios are positive. A family advances when its
fixed baseline is eligible; optional variants add robustness diagnostics but are
never required and can never replace that baseline.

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

- No defensible thesis stops the campaign; one surviving thesis is sufficient.
- A family that still fails preflight after one repair is rejected without a
  replacement; the other valid family may continue.
- Candidate execution failures are recorded and do not erase successful trials.
- One or two eligible families advance automatically; more than two are
  shortlisted to the two-candidate budget using the Selector with a deterministic
  stability-first fallback. Gates are never relaxed to fill a quota.
- No eligible family skips validation and sets outcome `NO_ELIGIBLE_STRATEGIES`.
- Validation verdicts, including `NOT_SUPPORTED` and `INSUFFICIENT_EVIDENCE`,
  remain independent research conclusions and do not prevent campaign completion.

## Terminal Outcomes

`ResearchCampaignResult.outcome` is the campaign's only terminal status:

| Outcome | Meaning |
| --- | --- |
| `COMPLETED` | Every selected baseline completed validation; inspect each independent verdict in the summary |
| `INSUFFICIENT_RESEARCH_EVIDENCE` | Thesis research or deterministic strategy preflight could not produce a usable family |
| `NO_EXECUTABLE_STRATEGIES` | At least one thesis survived, but no strategy family passed preflight |
| `DISCOVERY_INSUFFICIENT_EVIDENCE` | The shared discovery snapshot or campaign-level execution could not complete |
| `NO_ELIGIBLE_STRATEGIES` | No fixed baseline met the discovery eligibility rules |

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
