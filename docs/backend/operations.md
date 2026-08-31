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
| `make detector-start` / `make detector-stop` | Turn the Event Detector's automatic scanning on or off (runtime switch; no restart) |
| `make detector-status` / `make detector-events` | Inspect the detector and its recent detections |
| `make routing-start` / `make routing-stop` | Allow or stop detections starting full campaigns (billed; capped per day and per symbol) |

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
| `YFINANCE_TIMEOUT_SECONDS` | Timeout passed to each Yahoo Finance download | `20` |
| `VALIDATION_ACQUISITION_MAX_ATTEMPTS` | Initial Yahoo request plus bounded retry budget | `3` |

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
- The durable runtime is a separate API used by the frontend admin pages. The
  main `alpha_agents/` chat workspace does not submit jobs to it; typed Research
  campaigns are submitted directly to the runtime `POST /jobs` endpoint.
- Per-job Docker containers improve process isolation, but the runtime remains
  an experimental subsystem and should be reviewed before multi-tenant use.

### Research and Validation workflow network and smoke checks

The workflow sandbox joins only `k2-workflow-net`. That non-internal bridge
permits outbound HTTPS for Yahoo Finance and access to `runtime-api` for
best-effort trace delivery. Redis and Inngest are deliberately absent from that
network, and the sandbox launcher does not inject `REDIS_URL` or Docker
credentials into a job container. Both Research discovery and Validation use
the same bounded Yahoo timeout and acquisition-attempt settings.

`yfinance==1.1.0` is locked and checked during the workflow-image build. The
Yahoo timeout and acquisition-attempt controls above are runtime settings, not
planner inputs; `run_in_sandbox` forwards them into every child container.

Use the normal test suite with mocked provider responses. To opt in to a live,
explicitly dated Yahoo smoke request, run:

```bash
RUN_VALIDATION_NETWORK_SMOKE=1 uv run pytest agent_runtime/tests/test_validation_network_smoke.py -q
```

The smoke test does not require a model call. For a full real-sandbox job,
start the runtime with `make runtime-up`, submit a validation `JobSpec` with a
frozen hypothesis to `POST /jobs`, then poll `GET /jobs/{job_id}` and its trace
stream. A successful result includes the frozen request, symbol coverage,
`data_hash`, all validation evidence, and the compiled report.

When the full stack is running, the direct Validation form is available at
`http://localhost:3000/admin/validation` and submits the complete executable
`FrozenHypothesis` contract. The admin job detail page renders Validation
verdicts, provenance, and lifecycle traces, but currently displays compiled
evidence views as labeled JSON rather than charts, metric cards, and tables.

For a Research campaign, submit a `JobSpec` with
`workflow_kind="research"` and a matching `research_request`. The request must
contain dated evidence that does not exceed the runtime-derived discovery
cutoff. A successful `research_campaign` result contains compact discovery
artifacts and complete finalist Validation reports. The full stack exposes the
submission form at `http://localhost:3000/admin/research`; its job detail view
renders the campaign while retaining the shared trace and canonical JSON. See
the [Research Team guide](../design/research-team.md) for the contract and lifecycle.

## Production Deployment Status

`docker-compose.prod.yml` defines backend, frontend, Redis, Inngest, socket
proxy, and runtime services. The GitHub Actions deployment workflow is manually
triggered with `workflow_dispatch` and currently builds and publishes only the
backend and frontend images. Production Compose also references runtime and
workflow images, so those images must be published separately or the workflow
must be extended before a fresh full-stack production deployment can succeed.
