# Frontend agent guide

Start at `src/main.tsx`, then follow `src/App.tsx`. The route map—not an old
README diagram—is the authority for which frontend is active.

## Choose the right surface

| Task | Start here | Notes |
| --- | --- | --- |
| Product research workflow (`/`, `/runs/:id`) | `src/components/runtime/RuntimeWorkspace.tsx` | Active product surface. |
| Runtime workflow data, polling, or trace updates | `src/hooks/useRuntimeWorkspace.ts`, then `src/api/runtimeClient.ts` | Uses the runtime `/jobs` API and SSE. |
| Stage labels, ordering, trace-to-UI attribution | `src/api/runtimeWorkflowTopology.ts`, `src/api/runtimeWorkflowAdapter.ts` | Do not scatter backend stage-name knowledge into components. |
| Runtime campaign or validation report rendering | `src/components/runtime/reports/` | Preserve typed result and evidence-reference joins. |
| Operations/test console (`/admin/*`) | `src/pages/admin/` | Low-level console, separate from product UI. |
| Artifact/chat workspace | `src/app/AppShell.tsx`, `src/components/layout/`, `src/components/artifacts/` | Legacy/unrouted; see `docs/legacy-artifact-chat.md`. |

## Non-negotiable boundaries

- Prefer the simplest solution that meets the stated need (Occam's razor).
  Avoid new abstractions, dependencies, routes, state layers, or configuration
  unless the existing structure cannot express the requirement clearly.
- Preserve the product's minimal visual and interaction style: favor clear
  hierarchy, restrained controls, and purposeful content over decorative UI or
  feature density.
- `App.tsx` currently routes `/` to `RuntimeWorkspace`; do not treat `AppShell`
  as the product entry point unless a routing change explicitly reactivates it.
- Runtime API contracts mirror `agent_runtime/models.py` and
  `agent_runtime/api/job_submission/routes.py`. Change both sides together.
- Keep server-stage aliases and presentation ordering in
  `runtimeWorkflowTopology.ts`; keep trace/result folding in
  `runtimeWorkflowAdapter.ts`; keep rendering in components.
- The runtime and legacy chat paths use different transports. Read
  `src/api/AGENTS.md` before changing either one.
- Use the `@/` alias for `src/` imports. TypeScript is strict; do not suppress
  type failures or leave unused values behind.
- Do not edit generated `dist/`, dependencies in `node_modules/`, or local
  `.env` files as part of source work.

## Validation

There is currently no frontend test runner. For a frontend source change, run:

```bash
npm run lint
npm run build
```

Run commands from `frontend/`. `npm ci` is the clean, lockfile-faithful install
for CI; local development convention uses `npm install`.

## Keep docs accurate

Update the relevant documentation when changing routes, runtime API contracts,
environment variables, build/deployment behavior, workflow stage mapping, or
the active/legacy status of a surface. Keep each fact in one canonical place:

- `README.md`: human setup and current product orientation.
- `docs/architecture.md`: active route and data-flow map.
- `src/components/runtime/README.md`: runtime-specific invariants.
- `docs/legacy-artifact-chat.md`: archived artifact/chat design and migration
  guardrails.
- Scoped `AGENTS.md` files: local rules that apply only below that directory.
