# Alpha Agents

Alpha Agents is a personal quant copilot project built to make quantitative research faster and more accessible.
Goal: turn plain-English investment ideas into structured strategies, run backtests, and produce clear, defensible insights.

## Current Status

The full **data foundation pipeline (Steps 1-6)** is complete:

- Universe + metadata built (`metadata/symbols.csv`)
- Historical OHLCV/Adj Close ingested from yfinance (`data/raw/*.parquet`)
- Data cleaned and normalized (`data/clean/normalized_prices.parquet`)
- Partitioned Parquet storage written (`data/clean/year=YYYY/month=MM/*.parquet`)
- DuckDB query layer implemented (`scripts/query_duckdb.py`)
- Smoke validation implemented and passing (`scripts/smoke_test.py`)

## Project Layout

```text
data/
  raw/
  clean/
metadata/
  symbols.csv
scripts/
  build_universe.py
  ingest_yfinance.py
  clean_and_write_parquet.py
  query_duckdb.py
  smoke_test.py
docs/
  project_overview.md
  features.md
  data_step_summary.md
```

## Launching the App

### Quick Start — Full Stack (`make stack`)

Bring up **everything** (alpha_agents backend + frontend + the agent runtime: Redis,
Inngest, docker-socket-proxy, runtime-api, and the per-job `k2-workflow` sandbox
image) with one command. Requires **Docker**.

```bash
cp .env.example .env          # set K2_API_KEY; set GEMINI_API_KEY for live agent runs
make stack                    # builds images + docker compose up -d
```

Then open:

| URL | What |
|-----|------|
| `http://localhost:3000` | Frontend UI |
| `http://localhost:3000/admin` | Agent runtime **admin panel** (job list + live trace) |
| `http://localhost:3000/admin/chat` | **Test chat** — send a message, trigger a run, watch it stream |
| `http://localhost:8000` | alpha_agents backend API |
| `http://localhost:8100` | Agent runtime API (`/health`, `POST /jobs`) |
| `http://localhost:8288` | Inngest dashboard |

Manage the stack:

```bash
make stack-logs    # follow all logs
make stack-ps      # container status
make stack-down    # stop everything
make runtime-restart   # rebuild + recreate just runtime-api (after code changes)
```

> **Dev containers / remote hosts:** the stack serves the UI on port **3000**
> (in `.devcontainer/devcontainer.json` `forwardPorts`, usually auto-forwarded).
> If your browser is on a different machine, forward port **3000**. The admin
> panel reaches the runtime API through an nginx `/runtime` proxy, so only port
> 3000 needs forwarding.

For hot-reload development instead of the full container stack, use `make dev`
(below) plus `make runtime-up` for the agent runtime.

### Environment Variables

Copy `.env.example` to `.env` and set your K2 API key:

```bash
cp .env.example .env
```

#### Where to get the keys

| Key | Where to get it | Needed for |
|-----|-----------------|------------|
| `K2_API_KEY` | Your **K2 Think V2** account at [k2think.ai](https://www.k2think.ai) (MBZUAI). | The alpha_agents chat/analysis backend (`:8000`). |
| `GEMINI_API_KEY` | **Google AI Studio** → [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey) (free tier has rate limits → HTTP 429). | Live agent-runtime runs (the Antigravity analyst team). |
| `INNGEST_EVENT_KEY` / `INNGEST_SIGNING_KEY` | **Production only.** Self-hosted: pick any secret for the event key and generate a signing key with `openssl rand -hex 32` (set the same values on the `inngest` server and `runtime-api`). Or copy from the Inngest Cloud dashboard. | Self-hosted Inngest in prod (`INNGEST_DEV=0`). Not needed for local dev. |

#### Core variables (`.env`)

| Variable | Description | Default |
|----------|-------------|---------|
| `K2_API_KEY` | K2 Think V2 API key | **(required)** |
| `K2_BASE_URL` | K2 API base URL | `https://api.k2think.ai/v1` |
| `K2_MODEL` | K2 model name | `MBZUAI-IFM/K2-Think-v2` |
| `K2_TIMEOUT` | K2 request timeout (seconds) | `60` |
| `CORS_ORIGINS` | Comma-separated allowed browser origins | `http://localhost:5173,http://localhost:3000` |

#### Agent runtime (`agent_runtime/`)

| Variable | Description | Default |
|----------|-------------|---------|
| `GEMINI_API_KEY` | Gemini key for the Antigravity agents | (empty — required for a live run) |
| `RUNTIME_BACKEND` | Job store/broker: `memory` or `redis` | `memory` (compose sets `redis`) |
| `REDIS_URL` | Redis connection (store + trace stream) | `redis://localhost:6379/0` |
| `RUNTIME_API_URL` | Runtime API base (backend → runtime) | `http://localhost:8100` |
| `TRACE_COLLECTOR_URL` | Where the sandbox posts trace events | `http://runtime-api:8100` |
| `RUNTIME_SKILLS_DIR` | Skills dir inside runtime containers | `/app/skills` |

#### Inngest (execution engine)

| Variable | Description | Default |
|----------|-------------|---------|
| `INNGEST_DEV` | `1` = dev/self-host, `0` = production | `1` |
| `INNGEST_BASE_URL` | Self-hosted Inngest server URL | `http://localhost:8288` (compose: `http://inngest:8288`) |
| `INNGEST_EVENT_KEY` | Event key (production) | (empty) |
| `INNGEST_SIGNING_KEY` | Signing key, hex (production) | (empty) |

#### Per-job Docker sandbox

| Variable | Description | Default |
|----------|-------------|---------|
| `DOCKER_HOST` | Docker endpoint (via socket-proxy; unset = local daemon) | `tcp://docker-socket-proxy:2375` |
| `WORKFLOW_IMAGE` | Per-job sandbox image tag | `k2-workflow:latest` |
| `WORKFLOW_NETWORK` | Dedicated network for sandbox containers | `k2-workflow-net` |
| `SANDBOX_TIMEOUT_SECONDS` | Max wall-clock per job | `600` |
| `SANDBOX_CONCURRENCY` | Max concurrent sandbox runs (Inngest) | `3` |
| `GITHUB_REPO` | GHCR image prefix (used by `docker-compose.prod.yml`) | `your-org/k2-quant` |

#### Frontend (`frontend/.env`)

| Variable | Description | Default |
|----------|-------------|---------|
| `VITE_API_BASE_URL` | alpha_agents backend base URL | `http://localhost:8000` |
| `VITE_USE_MOCK_API` | Use the mock adapter (`true`) or real backend (`false`) | `true` |
| `VITE_RUNTIME_API_URL` | Agent runtime base for the admin panel (`/runtime` behind nginx, or `http://localhost:8100` in dev) | `http://localhost:8100` |

For local dev against the real backend, set the frontend env:

```bash
echo 'VITE_API_BASE_URL=http://localhost:8000' > frontend/.env
echo 'VITE_USE_MOCK_API=false' >> frontend/.env
echo 'VITE_RUNTIME_API_URL=http://localhost:8100' >> frontend/.env
```

> **Minimum to run the full stack:** set `K2_API_KEY` (backend) and
> `GEMINI_API_KEY` (live agent runs). Everything else has working defaults for
> `make stack` / local dev.

### Running

Start both backend and frontend (installs dependencies automatically):

```bash
make dev
```

Or start them separately:

```bash
make backend    # FastAPI on http://localhost:8000
make frontend   # Vite on http://localhost:5173
```

### Requirements

- Python 3.10+ and [uv](https://docs.astral.sh/uv/)
- Node.js 20+ and npm 10+

## Quick Start (data pipeline only)

### With uv (recommended)

```bash
uv sync --no-install-project   # create .venv and install dependencies

source .venv/bin/activate

# test run script 
uv run python scripts/smoke_test.py
```

Or activate the venv and run scripts directly:

```bash
source .venv/bin/activate
python scripts/smoke_test.py
```

### With pip

```bash
python3 -m pip install -r requirements.txt
python3 scripts/smoke_test.py
```

If you hit SSL issues while installing:

```bash
python3 -m pip install --user duckdb --trusted-host pypi.org --trusted-host files.pythonhosted.org
python3 -m pip install -r requirements.txt --trusted-host pypi.org --trusted-host files.pythonhosted.org
```

## Frontend Setup (for Backend Teammates)

If you are primarily working on backend and just need the UI running for integration:

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Frontend runs at: `http://localhost:5173`

### Integration Mode (use real backend)

In `frontend/.env`:

- set `VITE_USE_MOCK_API=false`
- set `VITE_API_BASE_URL` to your backend URL (for example `http://localhost:8000`)

Expected API routes:

- `POST /api/explore`
- `POST /api/strategy/plan`
- `POST /api/backtest/run`
- `GET /api/backtest/runs/{run_id}`
- `POST /api/backtest/diagnostics`
- `POST /api/backtest/variations`

### Frontend-only Mode (no backend running)

In `frontend/.env`, set `VITE_USE_MOCK_API=true` to use the mock adapter.

## Querying Data

### CLI

```bash
# Symbols in a sector
python3 scripts/query_duckdb.py symbols-by-sector --sector "Information Technology"

# Bars for specific symbols
python3 scripts/query_duckdb.py bars --symbols AAPL,MSFT --start-date 2020-01-01 --end-date 2020-01-10 --limit 10

# Bars for an entire sector
python3 scripts/query_duckdb.py bars --sector "Information Technology" --start-date 2010-01-01 --end-date 2015-12-31 --fields symbol,date,adj_close --limit 10
```

### Python

```python
from scripts.query_duckdb import DuckDBPriceQuery

q = DuckDBPriceQuery()
symbols = q.get_symbols_by_sector("Information Technology")
bars = q.get_bars(
    symbols=symbols[:10],
    start_date="2015-01-01",
    end_date="2015-12-31",
    fields=["symbol", "date", "adj_close"],
)
print(bars.head())
```

## Product Direction

Planned user-facing capabilities are documented in:

- `docs/project_overview.md`
- `docs/features.md`

These include Data Explorer, Strategy Backtest, Strategy Planner, Diagnostics, Guided Improvements, and Reproducible Reports.

## Agent Runtime Service (`agent_runtime/`)

A standalone service that runs agent jobs as **durable Inngest functions**. The
`alpha_agents` backend submits a job and polls for the result; execution (and, in a
later stage, a per-job Docker sandbox) is orchestrated by a self-hosted Inngest
server.

### Architecture

```
POST /jobs ──> runtime-api ──send event "agent/job.submitted"──> Inngest server
                  │                                                   │
   store QUEUED record (Redis JobStore)          calls back /api/inngest to execute
                  ▲                                                   │
GET /jobs/{id} ───┘◀── run_agent_workflow writes SUCCEEDED/FAILED + result
```

- `POST /jobs` → persists a `QUEUED` `JobRecord` and sends the event; returns a `job_id` immediately (fire-and-forget).
- Inngest calls the served `/api/inngest` endpoint to run `run_agent_workflow` durably (retries, resumable).
- The function writes status/result back to the Redis `JobStore`; **track a job by polling `GET /jobs/{id}`**.
- `JobSpec` accepts `history` (prior conversation turns) and `skills`, passed down to the agent.

### Run locally (Docker Compose)

```bash
docker compose up -d redis runtime-api inngest
curl -s localhost:8100/health         # {"status":"ok"}
curl -s localhost:8288/health         # Inngest server
# open the Inngest dashboard at http://localhost:8288

# submit a job, then poll it
JOB=$(curl -s -X POST localhost:8100/jobs -H 'content-type: application/json' \
  -d '{"session_id":"s1","message":"analyze AAPL"}' | jq -r .job_id)
curl -s localhost:8100/jobs/$JOB      # status: queued -> running -> succeeded
```

The local compose runs the Inngest **dev** server (`inngest dev`, no keys). It
syncs the app via `-u http://runtime-api:8100/api/inngest`.

### Environment (self-hosted Inngest)

| Variable | Local (`docker-compose.yml`) | Production (`docker-compose.prod.yml`) |
|---|---|---|
| `INNGEST_DEV` | `1` (dev server) | `0` (`inngest start`) |
| `INNGEST_BASE_URL` | `http://inngest:8288` | `http://inngest:8288` |
| `INNGEST_EVENT_KEY` | — | required |
| `INNGEST_SIGNING_KEY` | — | required (hex, even length) |
| `RUNTIME_BACKEND` | `redis` | `redis` |

Generate a production signing key with `openssl rand -hex 32` and set the same
`INNGEST_EVENT_KEY` / `INNGEST_SIGNING_KEY` on both the `inngest` and
`runtime-api` services.

## Production Deploy (DigitalOcean + GitHub Actions)

This repository includes a deployment workflow at `.github/workflows/deploy.yml`.
On push to `master`, it builds backend/frontend images, pushes them to GHCR,
then deploys on your Droplet using `docker-compose.prod.yml`.

### Required GitHub Secrets

- `DROPLET_HOST` (Droplet public IPv4)
- `DROPLET_USER` (for example `root`)
- `DROPLET_SSH_KEY` (private key content for SSH deploy user)
- `VITE_API_BASE_URL` (recommended: `/api`)

### Required server files

On your Droplet, keep these files in `/opt/k2-quant`:

- `docker-compose.prod.yml`
- `.env` with at least:
  - `K2_API_KEY`
  - `K2_BASE_URL`
  - `K2_MODEL`
  - `GITHUB_REPO=<owner>/<repo>`
  - `CORS_ORIGINS=<your-public-url>`
