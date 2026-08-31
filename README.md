# Alpha Agents

Alpha Agents is a research workspace for turning plain-English equity ideas into
inspectable market analysis, strategy definitions, deterministic backtests, and
evidence-led reports.

The project keeps numerical work in Python tools and uses Gemini for tasks that
benefit from language reasoning, such as intent routing, strategy drafting, and
explaining results. It is a research and prototyping system—not a brokerage or
live-trading platform.

## What Works Today

The main application supports four connected workflows:

| Workflow | Output |
| --- | --- |
| Explore market data | Price, return, volatility, and mover summaries for a selected universe |
| Plan a strategy | Validated entry/exit rules and generated signal code |
| Run a backtest | Portfolio metrics, equity and drawdown series, and simulated trades |
| Analyze a result | Deterministic diagnostics plus an optional model-assisted research report |

Historical daily OHLCV data is stored locally in partitioned Parquet files and
queried through DuckDB. Strategy code is validated before a deterministic
portfolio simulation runs against that data.

The repository also contains an experimental durable agent runtime. It runs
Google Antigravity agents as Inngest jobs in per-job Docker containers, stores
job state in Redis, and streams execution traces to the admin UI. It supports
three workflows: narrative Analyst jobs, direct Validation jobs, and a typed
Research campaign that turns evidence into theses and strategy families, runs
bounded discovery, selects finalists, and validates them on an untouched
period. The broader five-analyst evidence-gathering organization remains a
target architecture.

## Current Architecture

```mermaid
flowchart LR
    User[User]
    UI[React workspace]
    API[Alpha Agents API]
    Agent[Conversation agent]
    Tools[Data, strategy, and analysis tools]
    Data[(Parquet + metadata)]
    Results[Research artifacts]

    Admin[Runtime admin UI]
    Runtime[Agent runtime API]
    Inngest[Inngest]
    Sandbox[Per-job Docker agent]
    Redis[(Redis)]

    User --> UI --> API --> Agent --> Tools
    Tools --> Data
    Tools --> Results --> UI

    UI --> Admin --> Runtime
    Runtime --> Inngest --> Sandbox
    Runtime <--> Redis
    Sandbox --> Runtime
```

The application backend and durable agent runtime are currently separate
execution paths. The main research UI calls `alpha_agents/`; the `/admin` pages
call `agent_runtime/`. Research campaigns can be submitted from the runtime
admin panel or through `POST /jobs`; the admin job detail page renders campaign
results alongside the shared lifecycle trace.

## Quick Start

### Prerequisites

- Docker Desktop or another Docker installation with Compose for the full stack.
  The durable runtime also needs access to the Docker daemon so it can launch
  per-job workflow containers.
- Python 3.10+ and [uv](https://docs.astral.sh/uv/) for local backend and data
  development.
- Node.js 20+ and npm 10+ for local frontend development.
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/app/apikey)
  for live model-assisted research and agent-runtime jobs.

The repository already contains the local market-data and metadata files used
by exploration and backtesting. Local Inngest development does not require an
event key or signing key.

### Full Docker stack

```bash
cp .env.example .env
# Set GEMINI_API_KEY in .env for live model-assisted workflows.
make stack
```

`make stack` builds the per-job workflow image and starts the backend, frontend,
Redis, Inngest, Docker socket proxy, and runtime API.

> **Current frontend default:** the containerized research workspace is built
> in mock API mode because the frontend Docker build does not currently expose
> `VITE_USE_MOCK_API`. The runtime admin pages still use the real runtime API.
> For a real-backend research setup, use the local-development steps below and
> set `VITE_USE_MOCK_API=false` in `frontend/.env`.

Open:

| URL | Service |
| --- | --- |
| `http://localhost:3000` | Research workspace |
| `http://localhost:3000/admin` | Agent-runtime job list |
| `http://localhost:3000/admin/chat` | Agent-runtime test chat |
| `http://localhost:3000/admin/full-flow` | Competition Analyst → Research → Validation test |
| `http://localhost:3000/admin/validation` | Validation Team submission form |
| `http://localhost:3000/admin/research` | Research Team campaign submission form |
| `http://localhost:8000/api/health` | Main backend health check |
| `http://localhost:8100/health` | Agent-runtime health check |
| `http://localhost:8288` | Inngest dashboard |

To run one runtime team after `make stack`, use the matching admin page:

- **Research Team:** open `http://localhost:3000/admin/research`, review or
  replace the example dated evidence, and select **Start Research campaign**. This runs
  the complete Research campaign and automatically invokes the Validation Team
  for up to two discovery finalists; the browser then opens the job detail page
  with live status, traces, and results.
- **Validation Team only:** open `http://localhost:3000/admin/validation` and
  submit a frozen hypothesis when you want to bypass Research and validate one
  strategy directly.
- **Analyst workflow:** open `http://localhost:3000/admin/chat` to inspect the
  current standalone Analyst Team.
- **Full Flow test:** open `http://localhost:3000/admin/full-flow` to run the
  Analyst, Research, and Validation teams from one prompt. This competition
  demo maps Analyst claims directly into Research evidence, stamps evidence
  with the run date, and disables the research cutoff check. It demonstrates
  orchestration only and must not be treated as leakage-safe research.

`admin/research` is a browser route, not a `make` target. These admin pages use
the real runtime API even though the containerized research workspace at `/`
defaults to mock API mode. Live Research and Validation runs require
`GEMINI_API_KEY` and may fetch market data from Yahoo Finance.

The runtime can also start research on its own. The Event Detector watches the
watchlist for large price moves, volume spikes, earnings releases, and SEC
filings, and turns each into a full Analyst → Research → Validation campaign
without a user prompt.

Detection and routing are two independent switches, both **off** by default and
both flipped by an API call rather than a restart. Detection costs one Redis
write per event and is safe to leave on; every routed event runs a full campaign.

```bash
make detector-status                    # both switches, config, recent events
make detector-start                     # begin automatic scanning (cheap)
make detector-events                    # what it has found
make detector-scan SCAN=price_volume    # run one scan now, without waiting

make routing-start                      # let detections start campaigns (billed)
make routing-status                     # recent routing decisions, skips included
make routing-stop                       # stop starting campaigns; keep detecting
```

The first scan of a symbol seeds its cursor and emits nothing, so run
`make detector-scan` twice to see it fire. Detector-born jobs appear in `/admin`
under session `event-detector:<SYMBOL>`. Routing is capped at 20 campaigns/day
and 1 per symbol/day by default. See
[Event Detector](docs/design/event-detector.md).

Useful commands:

```bash
make stack-logs
make stack-ps
make stack-down
make runtime-restart
```

Confirm that the services are healthy:

```bash
curl http://localhost:8000/api/health
curl http://localhost:8100/health
curl http://localhost:8288/health
```

When running in a dev container or on a remote machine, forward port 3000 for
the containerized UI. Its nginx configuration proxies `/runtime` to the runtime
API, so the browser does not need direct access to port 8100 for admin pages.

### Local development

```bash
cp .env.example .env
make dev
```

This starts the FastAPI backend on `http://localhost:8000` and Vite on
`http://localhost:5173`. To use the real backend from Vite, create
`frontend/.env` with:

```dotenv
VITE_API_BASE_URL=http://localhost:8000
VITE_USE_MOCK_API=false
VITE_RUNTIME_API_URL=http://localhost:8100
```

Start the durable runtime separately when working on its admin pages:

```bash
make runtime-up
```

You can also start the application components independently:

```bash
make backend    # installs Python dependencies and serves FastAPI on :8000
make frontend   # installs frontend dependencies and serves Vite on :5173
```

For frontend-only work, set `VITE_USE_MOCK_API=true`; neither the main backend
nor a Gemini key is needed in that mode.

## Configuration

The checked-in [.env.example](.env.example) is the source for supported
environment variables. The most important settings are:

| Variable | Purpose | Default |
| --- | --- | --- |
| `GEMINI_API_KEY` | Model access for the main backend and Antigravity runtime | empty |
| `GEMINI_BASE_URL` | OpenAI-compatible Gemini endpoint used by the main backend | Google Generative Language API |
| `GEMINI_MODEL` | Main-backend model identifier | `gemini-3.6-flash` |
| `GEMINI_TIMEOUT` | Main-backend model timeout in seconds | `60` |
| `CORS_ORIGINS` | Browser origins allowed by the APIs | local frontend origins |
| `RUNTIME_BACKEND` | Runtime job store: `memory` or `redis` | `memory`; Compose uses `redis` |
| `AGENT_BACKEND` | Agent SDK that runs the analyst team: `antigravity` (Gemini) or `openai` (other models) | `antigravity` |
| `AGENT_API_KEY` | API key for the OpenAI-compatible endpoint (when `AGENT_BACKEND=openai`) | empty |
| `AGENT_BASE_URL` | OpenAI-compatible base URL for the `openai` backend | `https://api.k2think.ai/v1` |
| `AGENT_MODEL` | Model identifier for the `openai` backend | empty |
| `REDIS_URL` | Runtime job and trace store | `redis://localhost:6379/0` |
| `RUNTIME_SKILLS_DIR` | Skills directory mounted into the runtime | `/app/skills` |
| `INNGEST_DEV` | Development or production Inngest mode | `1` |
| `INNGEST_EVENT_KEY` | Inngest event authentication | empty; production only |
| `INNGEST_SIGNING_KEY` | Inngest request signing | empty; production only |
| `WORKFLOW_IMAGE` | Per-job agent image | `k2-workflow:latest` |
| `SANDBOX_TIMEOUT_SECONDS` | Runtime job wall-clock limit | `600` |
| `SANDBOX_CONCURRENCY` | Maximum concurrent sandbox jobs | `3` |

Inngest event and signing keys are required only for production mode. See the
[operations guide](docs/backend/operations.md) for the complete runtime and
deployment notes.

## Repository Layout

```text
alpha_agents/   Main FastAPI research backend, tools, data layer, backtester,
                and post-backtest analysis pipeline
agent_runtime/  Durable agent job service (pluggable Antigravity/OpenAI
                backends), sandboxed analyst workflow, and the Event Detector
config/         Event Detector watchlist, mounted into the runtime service
frontend/       React research workspace and runtime administration pages
data/           Raw and normalized historical market data
metadata/       Symbol, sector, and industry metadata
scripts/        Data ingestion, cleaning, querying, and validation utilities
skills/         Skills mounted into agent-runtime jobs
docs/           Product, runtime, implementation, and architecture documentation
```

## Data Pipeline

The repository includes scripts to build the symbol universe, ingest historical
data with `yfinance`, normalize it, write partitioned Parquet files, query it
through DuckDB, and run smoke validation.

```bash
uv sync --no-install-project --extra dev
uv run python scripts/smoke_test.py
```

Examples:

```bash
uv run python scripts/query_duckdb.py symbols-by-sector --sector "Information Technology"
uv run python scripts/query_duckdb.py bars --symbols AAPL,MSFT --start-date 2020-01-01 --end-date 2020-01-10 --limit 10
```

## Tests

```bash
uv run pytest alpha_agents/tests -q
uv run pytest agent_runtime/tests -q
cd frontend && npm run lint && npm run build
```

## Production Deployment

The repository includes `docker-compose.prod.yml` and a manually triggered
GitHub Actions workflow in `.github/workflows/deploy.yml`. The workflow expects
these repository secrets:

- `DROPLET_HOST`
- `DROPLET_USER`
- `DROPLET_SSH_KEY`
- `VITE_API_BASE_URL`

The production host must provide `/opt/k2-quant/docker-compose.prod.yml` and a
`.env` containing `GEMINI_API_KEY`, `CORS_ORIGINS`, and matching
`INNGEST_EVENT_KEY` and `INNGEST_SIGNING_KEY` values. The deployment workflow
exports `GITHUB_REPO` from the GitHub repository name; set it manually when
running production Compose outside that workflow.

The current workflow publishes backend and frontend images only. Production
Compose also expects runtime and workflow images, so publish those separately
or extend the workflow before deploying the complete runtime stack. See
[operations](docs/backend/operations.md) for details.

## Documentation

Start with the [documentation index](docs/README.md):

- [Product guide](docs/product-guide.md) — current user workflows and boundaries.
- [Current backend architecture](docs/backend/architecture.md) — implemented request, data, backtest, and analysis flows.
- [Agent runtime](docs/agent-runtime.md) — durable Analyst, Research, and Validation job execution.
- [Research Team](docs/design/research-team.md) — implemented typed research, discovery, selection, and validation campaign.
- [Validation Team](docs/design/validation-team.md) — implemented deterministic experiment and evidence-review pipeline.
- [Research organization architecture](docs/design/README.md) — implemented Research and Validation teams and the target typed Analyst handoff.
