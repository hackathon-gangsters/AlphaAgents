# Legacy artifact/chat workspace

## Status

This subsystem is present in the repository but is **not routed by
`src/App.tsx`**. The active product at `/` is the runtime workflow workspace.
Do not extend, remove, or reconnect this code casually: first decide whether
the intended work is a shared component change, a deliberate reactivation, or
a retirement/migration.

## Ownership map

```text
app/AppShell.tsx
  -> layout/{InitialHomepage,LeftSidebar,CenterWorkspace,RightPanel}
     -> hooks/usePromptSubmission.ts
        -> api/contracts.ts
           -> wsClient.ts (streaming WS) or mock/real adapters (HTTP)
     -> store/uiStore.ts
     -> components/artifacts/*
```

- `AppShell.tsx` composes the former three-panel artifact workspace.
- `store/uiStore.ts` owns its chat, session, artifact, and streaming state.
- `usePromptSubmission.ts` coordinates its prompt submission.
- `api/contracts.ts` handles streaming chat events and non-streaming adapter
  selection.
- `wsClient.ts` connects to `WS /api/chat/ws`; `realAdapter.ts` calls
  `POST /api/chat`; `mockAdapter.ts` supplies local fixtures.
- `components/artifacts/` renders former chat-generated artifacts. Some of its
  broadly useful renderers are also imported by current runtime components, so
  verify importers before changing a shared artifact view.

## Contract and state rules

The streaming protocol uses `intent`, `timeline`, `tool_start`, `tool_end`,
`text_delta`, `artifact`, `done`, and `error` frames. Transport shapes live in
`src/types/api.ts`; artifact payload shapes live in `src/types/artifact.ts`.

Current code has separate session IDs for the Zustand legacy workspace and the
module-level non-streaming helper. Preserve that distinction unless a scoped
migration unifies the entire flow.

An artifact type change belongs in the type definition, API event mapping,
renderer, and fixture. The historical extension path is:

1. Add the payload type in `src/types/artifact.ts`.
2. Update API handling in `src/types/api.ts` and `src/api/contracts.ts`.
3. Add a renderer under `src/components/artifacts/`.
4. Add the legacy workspace switch/rendering branch if it is being reactivated.
5. Update `src/api/mockAdapter.ts` for local contract coverage.

## Reactivation or retirement checklist

Before reintroducing a route, define the intended source of truth for sessions,
transport, and artifact persistence; compare it with the runtime `/jobs` API;
and document whether the new surface replaces or complements the runtime
workspace. Before deletion, map direct imports (especially from
`components/runtime/AgentOutput.tsx`) and remove the obsolete contract in one
coherent change.

