# Runtime UI

The runtime UI is the product-facing view of agent execution. The Admin pages
remain a separate low-level console for raw jobs and traces.

## Data flow

1. `runtimeClient.ts` owns HTTP and SSE transport.
2. `useRuntimeWorkspace.ts` owns polling, trace subscription, submission, and
   React Query cache updates.
3. `runtimeWorkflowAdapter.ts` converts API jobs and trace events into the
   presentation-neutral types in `runtimeWorkflowTypes.ts`.
4. `RuntimeWorkspace.tsx` coordinates routing and selects the start, loading,
   unavailable, or active-run view.
5. Components in this directory render the workflow and selected-agent report.

Keep parsing and layout calculations outside React components. Structured tool
measurements belong in `evidenceMetrics.ts`; fan-out geometry belongs in
`workflowLayout.ts`.

## Workflow graph scaling

The current graph supports any number of direct orchestrator children without
breaking: its canvas grows linearly and the panel scrolls horizontally. It is
best suited to roughly two to six visible subagents.

It does not yet represent nested delegation. The current trace contract does
not provide a stable parent execution identifier, so the adapter assigns every
subagent to the orchestrator. Supporting large or multi-level workflows should
add parent/run identifiers to trace events, then replace the one-level fan-out
layout with a layered tree/DAG layout and viewport controls or virtualization.
