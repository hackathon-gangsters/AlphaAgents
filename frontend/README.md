# Alpha Agents frontend

This React application has three distinct UI surfaces:

- **Runtime workspace** — the active product at `/` and `/runs/:id`; it starts
  and inspects durable research workflows through the runtime API.
- **Admin console** — `/admin/*` pages for raw jobs, submissions, results, and
  trace inspection.

The older artifact/chat workspace remains in the source tree but is not routed
by `src/App.tsx`. Its architecture and migration guardrails are documented in
[`docs/legacy-artifact-chat.md`](docs/legacy-artifact-chat.md).

## Requirements

- Node.js 20+ (CI and Docker use Node 22)
- npm 10+
- Docker Desktop and a Gemini API key for live workflow runs

## Local development

```bash
cp .env.example .env                       # add GEMINI_API_KEY
cp frontend/.env.example frontend/.env
make runtime-up
make frontend
```

Run these commands from the repository root. Vite serves the UI at
`http://localhost:5173`; the runtime API, Redis, and Inngest run in Docker. For
an all-Docker setup, use `make stack` instead. The older `alpha_agents` API has
been retired.

## Environment

| Variable | Default | Used by |
| --- | --- | --- |
| `VITE_RUNTIME_API_URL` | `http://localhost:8100` | Active runtime workspace and admin console |

`VITE_API_BASE_URL` and `VITE_USE_MOCK_API` remain in source only for the
unrouted legacy artifact/chat workspace and are not needed for setup.

In the production container, nginx proxies `/runtime/` to the runtime service
and returns `410 Gone` for the retired `/api/` path. The browser therefore uses
a same-origin runtime path rather than a direct service URL.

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

## Runtime financial charts

The active runtime workspace renders typed chart data with ECharts; it does not
receive graph images or use the legacy chat/backtest transport. Charts appear
in `/runs/:id` as validated artifacts arrive and reconcile with the terminal
job result when the run completes.

- **Historical performance** shows baseline strategy-versus-benchmark equity
  growth and drawdown for each selected configuration, plus existing
  cost/delay stress-test and market-period comparisons.
- **Validation execution** shows cumulative strategy-versus-benchmark returns,
  drawdown, and available parameter, execution-assumption, and subperiod
  robustness comparisons.
- **Investigator nodes** show their standard domain charts while running and
  any additional chartable evidence cited by their validated reports. Terminal
  results are authoritative and replace progressive chart data.

Equity series retain their backend values and are indexed to 100 only for the
comparison display. Drawdown points are decimal values in the runtime contract
and are converted to percentages in the presentation layer. Raw trades,
entry/exit markers, candlesticks, and portfolio-accounting series are not part
of the normal runtime chart payload.

See [`src/components/runtime/README.md`](src/components/runtime/README.md) for
the detailed runtime artifact and chart contract.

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
