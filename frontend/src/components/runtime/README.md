# Runtime UI

The runtime UI is the product-facing view of agent execution. Admin pages stay
separate as a low-level console for raw jobs, requests, results, and traces.

## Data flow

1. `runtimeClient.ts` owns HTTP and SSE transport.
2. `useRuntimeWorkspace.ts` owns polling, trace subscription, full-flow
   submission, conditional stored-evidence retrieval, and React Query cache
   updates.
3. `runtimeWorkflowTopology.ts` is the single mapping from backend stage names
   to product-facing teams, labels, descriptions, and ordering.
4. `runtimeWorkflowAdapter.ts` folds a job, its trace, progressive validated
   stage artifacts, and its typed result envelope into the presentation-neutral
   types in `runtimeWorkflowTypes.ts`.
5. Components in this directory render the vertical pipeline and selected
   stage. Product-facing campaign and validation documents live in `reports/`.
   The final Research Report is decision-focused; detailed research, strategy,
   testing, and audit information stays with its originating workflow node or
   in the Admin console.

Keep backend stage-name knowledge in the topology and adapter. Keep parsing and
layout calculations outside React components.

## Where to make a change

- Change the runtime HTTP or SSE transport in `src/api/runtimeClient.ts`.
- Change frontend wire contracts in `src/api/runtimeTypes.ts`, alongside the
  matching backend model.
- Change stage aliases, labels, team grouping, or ordering in
  `src/api/runtimeWorkflowTopology.ts`.
- Change trace attribution, result summaries, or evidence joins in
  `src/api/runtimeWorkflowAdapter.ts`.
- Change polling, selected-job state, or the product full-flow submission in
  `src/hooks/useRuntimeWorkspace.ts`.
- Change visual layout and interaction in this directory; campaign and
  validation report layouts live in `reports/`.

## Full-flow topology

The main submission route uses the runtime's `full` workflow:

```text
Analyst Team → Analyst handoff → Research Team
             → Validation Team (one selectable view per finalist) → Campaign result
```

The workflow pane renders this topology as a top-to-bottom map rather than
nested team cards. Coordinator, agents, deterministic stages, and artifacts
remain peer cards; a borderless, low-contrast background zone and compact
label identify each Analyst, Research, or Validation team. The Coordinator
connects directly to the Research Planner, specialist branches converge into
the Analyst handoff, and Validation investigator branches converge into the
Research Judge. Drag empty map space to pan; use pinch or Ctrl/Cmd-wheel to
zoom, or the persistent map controls to zoom and fit the graph to width.

The five standard Analyst specialists are always present in the workflow view.
Their lifecycle events update those nodes, while unselected specialists remain
visible as skipped and do not connect onward to the Analyst handoff; unknown
future specialists can still be added dynamically.
Structured Analyst JSON text is attached by the payload's `analyst` identifier
(including the `market_research` compatibility alias), so concurrent Analyst
completion does not depend on whichever stage happened to be active last.
That direct text is progressive and best-effort: when it is absent from a
trace, the accepted Analyst handoff reconciles its normalized reports onto the
matching specialist nodes without copying handoff activity to those nodes.
Direct Analyst and Validation investigator runs apply task-local actor context
to their trace events, allowing concurrent tool calls to remain attached to
their originating specialist. Research stages are known workflow boundaries.
Each `finalist_validation; <hypothesis_id>` event creates an independent
Validation Team group. Campaign maps render one group at a time and use
numbered selector buttons to switch finalists, so the current maximum of two
sequential finalists does not make the map unnecessarily tall or merge their
reports. Direct Validation workflows keep their single unnumbered team.

Direct Antigravity agents stream raw `text` events while they generate. The
runtime emits a versioned `artifact` trace event only after a typed response or
deterministic stage result is accepted. The selected-stage pane is
activity-first: it opens compact execution activity while a node is running,
including live raw output, and presents the validated artifact beneath it. The
terminal job result remains the authority for complete campaign reports and
chart data. Discovery artifacts retain full daily baseline equity and drawdown
series plus each shared full-window benchmark equity curve. The UI renders
those as indexed strategy-versus-benchmark and drawdown charts, while existing
stress and subperiod metrics render as compact comparison charts. Validation
execution artifacts add standard performance, drawdown, and available
robustness chart views. Investigator artifacts add their cited views and their
domain's standard chart views, so graphs render before the final job result;
the terminal result replaces progressive data. Canonical drawdowns remain
decimals in the contract and become percentages only in the presentation
layer. Raw trades and portfolio-accounting series are intentionally omitted
from the runtime chart payload.
Validation trace events include `execution_id` and direct-agent text includes
an `attempt` number so replay and repairs stay attached to the right stage.

Unreached stages become `skipped` when a campaign ends at an evidence boundary.
Recovered Analyst specialist exceptions become completed empty reports with a
neutral coverage limitation. Their technical diagnostics remain in the Admin
trace and logs, and must not make a product workflow node appear failed.

## Claims and evidence

The selected-agent UI reads the job document from `GET /jobs/{job_id}` and, for
Analyst and full workflows, retrieves the stored evidence collection from
`GET /jobs/{job_id}/evidence`. Analyst findings join `finding.evidence_id` to
the Analyst bundle or typed Research input record with the same `evidence_id`.
Each Analyst publishes evidence when its validated report completes, and the
workspace refreshes the collection immediately without waiting for the other
parallel Analysts.
Thesis supporting and conflicting references use that same evidence collection.
Strategy Selector reasons resolve their registered
`diagnostics.<candidate_id>.<field>` paths against campaign discovery
diagnostics. Validation conclusions join each `evidence_refs` entry to
`report.views[].evidence_ref`, whose `data` is the deterministic compiled
evidence view.

Keep these joins exact. An unresolved reference is displayed as unavailable;
it must not be guessed from nearby trace activity or tool order.

## Product-language and evidence presentation

The runtime workspace is a reader-facing product surface, not a raw runtime
inspector. Backend contracts, stage IDs, evidence references, and canonical
payloads remain unchanged; the presentation layer translates them only for
`/` and `/runs/:id`. The `/admin/*` console intentionally continues to show
the full-fidelity operational view.

- `src/api/runtimeWorkflowTopology.ts` owns user-facing workflow-stage labels
  and descriptions. Keep role names such as **Fundamental Analyst** and
  **Research Judge**, but do not expose backend stage names in components.
- `evidencePresentation.ts` owns source labels, friendly contexts, finance-aware
  field labels, values, chart titles, and activity-tool names. Add provider or
  reference fallbacks there rather than spreading backend-name parsing through
  visual components.
- `ClaimEvidenceList.tsx` presents a claim with a compact source chip and a
  navigable reference surface. Analyst result views also reuse its evidence
  detail renderer for a visible, per-analyst evidence section below the
  findings. Explicit retained source metadata wins; contextual fallbacks are
  used only when it is absent. Unavailable references remain openable and are
  clearly marked as unavailable.
- Evidence popovers show only the provider, context, date, relationship, and
  formatted values; do not repeat that payload in a technical disclosure.
  Report-level technical disclosures retain hashes, metadata, and canonical/raw
  values where an audit trail is useful without making the evidence reading
  flow feel like an API response.
- Small flat numeric records render as metric summaries. Render a chart only
  for an explicit chart payload or a meaningful labeled series; do not infer a
  chart solely because a record contains several numbers.

These are presentation rules, not data transformations: never infer a missing
currency or unit, invent a source-quality rating, or alter the evidence payload
to make a label read better.

## Contract limitations

The current trace event has no event ID, parent execution ID, sequence number,
or actor context on older backend-generated tool/text events. Self-identifying
Analyst reports and uniquely owned Analyst or Validation tool names are safe
compatibility exceptions. New direct specialist traces carry task-local actor
context. Stage lifecycle events identify their actor, so team progress is
reliable. Truly ambiguous legacy activity stays on the workflow coordinator
rather than being misattributed.

For arbitrary nested or concurrent delegation, extend the backend trace with:

- stable `event_id` and monotonic `sequence`;
- `execution_id`, `parent_execution_id`, and `workflow_stage_id`;
- actor-scoped tool/text events;
- explicit artifact/result events.

The runtime's `full` workflow is currently a competition shortcut. It
adapts Analyst claims into Research evidence and disables evidence-date cutoff
enforcement. The UI surfaces that limitation and must not present it as
leakage-safe research.
