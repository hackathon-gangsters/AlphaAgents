# Alpha Agents frontend

This React application has three distinct UI surfaces:

- **Runtime workspace** — the active product at `/` and `/runs/:id`; it starts
  and inspects durable research workflows through the runtime API.
- **Admin console** — `/admin/*` pages for raw jobs, submissions, results, and
  trace inspection.
- **Workflow demo** — a local, deterministic `/demo` prototype with no runtime
  requests.

The older artifact/chat workspace remains in the source tree but is not routed
by `src/App.tsx`. Its architecture and migration guardrails are documented in
[`docs/legacy-artifact-chat.md`](docs/legacy-artifact-chat.md).

## Requirements

- Node.js 20+ (CI and Docker use Node 22)
- npm 10+

## Local development

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Vite serves the UI at `http://localhost:5173`.

The active runtime workspace needs the runtime API to create and inspect jobs:

```bash
make runtime-up
```

For the complete local stack, including the primary backend and frontend, use
`make stack` from the repository root.

## Environment

| Variable | Default | Used by |
| --- | --- | --- |
| `VITE_RUNTIME_API_URL` | `http://localhost:8100` | Active runtime workspace and admin console |
| `VITE_API_BASE_URL` | `http://localhost:8000` | Legacy HTTP chat path |
| `VITE_USE_MOCK_API` | `true` | Legacy non-streaming chat adapter only |

In the production container, nginx proxies `/api/` to the primary backend and
`/runtime/` to the runtime service. The browser therefore uses same-origin
paths rather than direct service URLs.

## Routes

| Route | Purpose |
| --- | --- |
| `/` | Start a full runtime research campaign or select an existing run |
| `/runs/:id` | Inspect live or completed runtime workflow state |
| `/admin` | Runtime job list |
| `/admin/chat` | Analyst workflow console |
| `/admin/full-flow` | Competition Analyst → Research → Validation console flow |
| `/admin/validation` | Direct validation submission |
| `/admin/research` | Typed research-campaign submission |
| `/demo` | Local deterministic workflow prototype |

## Validation

The frontend currently has no test runner. Run these checks for frontend source
changes:

```bash
npm run lint
npm run build
```

## Documentation map

- [`AGENTS.md`](AGENTS.md) — agent start point, navigation, boundaries, and
  validation rules.
- [`docs/architecture.md`](docs/architecture.md) — active route and data-flow
  map.
- [`src/components/runtime/README.md`](src/components/runtime/README.md) —
  runtime topology, evidence, and trace-attribution invariants.
- [`src/api/AGENTS.md`](src/api/AGENTS.md) — runtime versus legacy transport
  boundaries and contract-change checklist.
- [`docs/legacy-artifact-chat.md`](docs/legacy-artifact-chat.md) — the
  unrouted artifact/chat workspace.
