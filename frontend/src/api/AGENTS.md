# API boundary guide

This directory has two separate transports. Do not mix their types, URLs, or
behavior without an explicit migration.

## Active runtime API

The runtime workspace and admin pages use `runtimeClient.ts`:

- `POST /jobs` — submit a job.
- `GET /jobs` and `GET /jobs/:id` — list and inspect jobs.
- `GET /jobs/:id/evidence` — retrieve stored Analyst evidence.
- `GET /jobs/:id/stream` — SSE trace stream.

`runtimeTypes.ts` mirrors serialized models in
`agent_runtime/models.py`; endpoint behavior is defined in
`agent_runtime/api/job_submission/routes.py`. When either side changes:

1. Update the backend model and route behavior.
2. Update the matching frontend runtime type.
3. Adjust `runtimeClient.ts` only for transport behavior.
4. Update topology/adapter handling, then product or admin rendering.
5. Update documentation and run lint/build.

`runtimeWorkflowTopology.ts` is the only owner of backend-stage aliases,
presentation labels, grouping, and order. `runtimeWorkflowAdapter.ts` is the
only owner of trace/result/evidence folding. Ambiguous legacy trace activity
must remain unattributed rather than guessed.

## Legacy chat API

`client.ts`, `contracts.ts`, `wsClient.ts`, `mockAdapter.ts`, and
`realAdapter.ts` belong to the currently unrouted artifact/chat workspace:

- `POST /api/chat` is the non-streaming HTTP path.
- `WS /api/chat/ws` is the streaming path.
- `VITE_USE_MOCK_API` selects only the non-streaming mock versus real adapter.

See `../../docs/legacy-artifact-chat.md` before changing this code.

## URLs and deployment

`config/env.ts` defines local defaults. The production nginx configuration
proxies `/api/` and `/runtime/`, so avoid baking deployment hostnames into API
callers. Keep the API path relative to its configured base URL.

