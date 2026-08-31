# Frontend architecture

## Active route map

`src/main.tsx` mounts `App` inside `AppProviders`. `App.tsx` is the source of
truth for routes.

| Route | Surface | Primary owner |
| --- | --- | --- |
| `/` | Start a runtime research campaign or select a prior run | `components/runtime/RuntimeWorkspace.tsx` |
| `/runs/:id` | Inspect a selected runtime run | `components/runtime/RuntimeWorkspace.tsx` |
| `/admin` and `/admin/*` | Runtime operations and request/result console | `pages/admin/` |

The product UI is not the legacy `AppShell`. That component and its artifact
chat dependencies are currently not mounted by `App.tsx`.

## Runtime product flow

```text
RuntimeWorkspace
  -> useRuntimeWorkspace
     -> runtimeClient: /jobs HTTP + /jobs/:id/stream SSE
     -> React Query: jobs, selected job, and conditional evidence polling
     -> runtimeWorkflowAdapter
        -> runtimeWorkflowTopology + runtimeWorkflowTypes
           -> WorkflowPanel and AgentInspector
              -> runtime reports and evidence/chart components
```

`useRuntimeWorkspace` submits `workflow_kind: "full"` from the product start
screen, polls the job list, polls an active job until it is terminal, and
subscribes to its trace stream. For Analyst and full workflows it also fetches
the stored evidence collection. The adapter turns wire models, trace events,
and evidence into the presentation-neutral runtime view model.

## Ownership map

| Directory or file | Owns | Avoid placing here |
| --- | --- | --- |
| `src/app/` | Providers and legacy shell composition | Product route selection |
| `src/api/runtimeClient.ts` | Runtime HTTP and SSE transport | View-specific mappings |
| `src/api/runtimeTypes.ts` | Frontend representation of runtime wire contracts | Presentation state |
| `src/api/runtimeWorkflowTopology.ts` | Server-stage aliases, UI labels, groups, order | Component rendering |
| `src/api/runtimeWorkflowAdapter.ts` | Folding jobs, traces, evidence, and results into a view model | Layout markup |
| `src/hooks/useRuntimeWorkspace.ts` | Query, polling, trace subscription, product submission | Display formatting |
| `src/components/runtime/` | Product workflow UI | Backend contract parsing outside the adapter |
| `src/components/runtime/reports/` | Typed campaign and validation reports | Admin-console formatting |
| `src/pages/admin/` | Low-level job views and submission forms | Product workflow composition |
| `src/components/layout/`, `src/components/artifacts/`, `src/store/uiStore.ts` | Legacy artifact/chat workspace | New product work without an explicit reactivation plan |

## Extension paths

### Add or change a runtime stage

1. Change the runtime contract in the backend and `src/api/runtimeTypes.ts`.
2. Add the stage or alias in `src/api/runtimeWorkflowTopology.ts`.
3. Teach `src/api/runtimeWorkflowAdapter.ts` how to attribute its trace and
   summarize its result.
4. Update the owning runtime component or report.
5. Update `src/components/runtime/README.md` and contract docs if the behavior
   changes.

### Add or change a runtime API field

1. Treat the Python runtime model as the server source of truth.
2. Update the matching frontend wire type before consuming the field.
3. Keep parsing and defaulting at the client/adapter boundary.
4. Preserve unresolved evidence references as unavailable; never infer them
   from nearby trace events.

## Visual and build conventions

- The product follows minimalism: interfaces should expose the essential
  workflow, evidence, and controls without ornamental elements or competing
  interaction patterns.
- Apply Occam's razor to implementation: extend an existing component, type,
  hook, or adapter when it cleanly fits; introduce a new layer or dependency
  only when it materially reduces complexity.
- `src/index.css` imports Tailwind plus `styles/theme.css` and
  `styles/globals.css`.
- Vite maps `@/` to `src/`.
- Production builds use nginx to proxy `/api/` to the main backend and
  `/runtime/` to the runtime service. Local Vite defaults are configured in
  `src/config/env.ts`.
- There is no frontend test runner today. Lint and build are required checks
  for frontend source changes.

For runtime-specific evidence and trace-attribution rules, read
`src/components/runtime/README.md`. For the unmounted artifact/chat stack, read
`docs/legacy-artifact-chat.md`.
