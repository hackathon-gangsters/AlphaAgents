# Operations and Development

**Status: current, except where noted.** This page covers the main backend and
the services used by the experimental durable agent runtime. The root
[README](../../README.md) is the shorter project entry point.

## Configuration

`alpha_agents/config.py` loads the project-root `.env` and supplies:

| Variable          | Purpose                                 | Default                                                    |
| ----------------- | --------------------------------------- | ---------------------------------------------------------- |
| `GEMINI_API_KEY`  | Gemini API credential                   | empty (required for live model use)                        |
| `GEMINI_BASE_URL` | Gemini OpenAI-compatible API base URL   | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| `GEMINI_MODEL`    | Model identifier                        | `gemini-3.6-flash`                                         |
| `GEMINI_TIMEOUT`  | Model request timeout in seconds        | `60`                                                       |
| `CORS_ORIGINS`    | Comma-separated API CORS origins        | localhost Vite/React defaults                              |

The data layer expects project-relative sources configured in code:

- `data/clean/year=*/month=*/*.parquet`
- `metadata/symbols.csv`

## Local Development

Use the root Make targets for normal development:

```bash
make dev       # backend and frontend development setup
make backend   # FastAPI service
make frontend  # Vite frontend
make stack     # Docker-based full stack
```

The FastAPI application is `alpha_agents.api.app:app`. Its health endpoint is
`GET /api/health`.

The commands have different scopes:

| Command | Starts |
| --- | --- |
| `make dev` | Main backend and Vite frontend |
| `make runtime-up` | Redis, Inngest, socket proxy, runtime API, and workflow image |
| `make stack` | Main application and all runtime services in Docker |

The main backend listens on port 8000. The runtime API listens on 8100, and the
local Inngest dashboard listens on 8288. The containerized frontend exposes the
research workspace and runtime admin pages on port 3000.

## Runtime Configuration

The runtime reads these principal settings from `.env` and Compose:

| Variable | Purpose | Local default |
| --- | --- | --- |
| `RUNTIME_BACKEND` | Job-record store implementation | `memory`; Compose sets `redis` |
| `REDIS_URL` | Job and trace store | `redis://localhost:6379/0` |
| `RUNTIME_SKILLS_DIR` | Skills directory visible to the runtime | `/app/skills` |
| `TRACE_COLLECTOR_URL` | Runtime endpoint receiving sandbox traces | empty outside Compose |
| `INNGEST_DEV` | Selects local/development Inngest behavior | `1` |
| `INNGEST_BASE_URL` | Inngest server address | `http://localhost:8288` |
| `WORKFLOW_IMAGE` | Per-job Docker image | `k2-workflow:latest` |
| `WORKFLOW_NETWORK` | Network attached to sandbox containers | unset outside Compose |
| `SANDBOX_TIMEOUT_SECONDS` | Per-job wall-clock limit | `600` |
| `SANDBOX_CONCURRENCY` | Maximum concurrent workflow jobs | `3` |

Production Inngest also requires matching `INNGEST_EVENT_KEY` and
`INNGEST_SIGNING_KEY` values on the Inngest and runtime services.

## Tests

Backend tests live in `alpha_agents/tests/`. Run the focused suite while editing a
subsystem, then the package suite before merging:

```bash
uv run pytest alpha_agents/tests -q
uv run pytest agent_runtime/tests -q
```

Key coverage groups include API routes, WebSocket streaming, agent
orchestration, data queries/tools, strategy/backtest execution, and analysis
store/pipeline/report behavior.

## Operational Constraints

- Chat/session and analysis state are process-local in the current backend;
  restarting the process clears them.
- Market data is read from local Parquet and metadata files, not fetched by a
  request handler.
- Generated strategy code is validated and executed through the backtest
  sandbox. See [Backtesting](backtesting.md).
- The durable runtime is a separate API used by the frontend admin pages; the
  main research workflow does not submit its work to that runtime today.
- Per-job Docker containers improve process isolation, but the runtime remains
  an experimental subsystem and should be reviewed before multi-tenant use.

## Production Deployment Status

`docker-compose.prod.yml` defines backend, frontend, Redis, Inngest, socket
proxy, and runtime services. The GitHub Actions deployment workflow is manually
triggered with `workflow_dispatch` and currently builds and publishes only the
backend and frontend images. Production Compose also references runtime and
workflow images, so those images must be published separately or the workflow
must be extended before a fresh full-stack production deployment can succeed.
