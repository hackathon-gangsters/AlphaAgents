# Alpha Agents

Alpha Agents is a multi-agent quantitative research pipeline. It separates evidence gathering, thesis formation, strategy design, discovery, and validation - while every investment decision remains human. Alpha Agents is built by engineers with experience at NVIDIA, Ericsson, and leading companies across Southeast Asia, alongside PhD-level researchers from UIUC and NUS. We combine industry engineering with rigorous quantitative research.

## Overview

The app turns an equity idea into a research artifact: **explore** data, **plan** a strategy, **backtest** it deterministically, **analyze** the result.

#### Current Architecture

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

## Agents

#### Analyst Team

An orchestrator interprets the user's question, dispatches only the relevant specialist subagents below in parallel, and consolidates their findings into an analysis report — the evidence the Research Team draws on to construct its hypotheses:

| Agent       | Functions                                                    |
| ----------- | ------------------------------------------------------------ |
| News        | Searches asset-specific and global news for relevant events  |
| Sentiment   | Gathers social and retail chatter and scores sentiment       |
| Fundamental | Gets financial statements and computes valuation metrics     |
| Market      | Computes price, volume, volatility, and drawdown metrics     |
| Macro       | Gets economic series and releases and derives macro measures |

#### Research Team

Two agents turn analyst evidence into candidate strategies, then bounded discovery selects finalists:

| Agent               | Functions                                                        |
| ------------------- | ---------------------------------------------------------------- |
| Thesis Researcher   | Turns cited evidence into evidence-bound candidate theses        |
| Strategy Researcher | Translates completed theses into executable strategy-family code |

#### Validation Team

Runs a deterministic experiment on a frozen hypothesis, then three investigators and a verdict step review it on an untouched period, independent of the Research Team:

| Agent                    | Functions                                                                                                           |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------- |
| Performance Investigator | Reviews realized returns, attribution, and rolling performance                                                      |
| Risk Investigator        | Reviews drawdown episodes, tail risk, and worst-period behavior                                                     |
| Robustness Investigator  | Compares parameter variants, subperiods, execution assumptions, and liquidity costs                                 |
| Verdict                  | Synthesizes the three investigator reports into a SUPPORTED, MIXED, NOT_SUPPORTED, or INSUFFICIENT_EVIDENCE outcome |

## Quick Start

### Prerequisites

- Python 3.10+ and [uv](https://docs.astral.sh/uv/), for the backend and data work.
- Node.js 20+ and npm 10+, for the frontend.
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/app/apikey), for live model-assisted research and agent-runtime jobs.
- Docker Desktop (or another Docker install) with Compose, only if you use the Docker alternative below. The durable runtime also needs Docker daemon access so it can launch per-job workflow containers.

The repository already includes the local market-data and metadata files used by exploration and backtesting, so no data download is required to get started.

### 1. Clone the repository

```bash
git clone <this-repo-url>
cd AlphaAgents
```

### 2. Install dependencies

```bash
uv sync --no-install-project --extra dev
cd frontend && npm install && cd ..
```

### 3. Configure your API keys

```bash
cp .env.example .env
# set GEMINI_API_KEY in .env
# set FRED_API_KEY in .env — free key: https://fred.stlouisfed.org/docs/api/api_key.html
```

`GEMINI_API_KEY` powers the model-assisted workflows and agent-runtime jobs; `FRED_API_KEY` is required only for the Macro Analyst's economic-data calls.

### 4. Run it

```bash
make dev
```

This starts the FastAPI backend on `http://localhost:8000` and Vite on `http://localhost:5173`. To use the real backend from Vite instead of its mock API, create `frontend/.env` with:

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

For frontend-only work, set `VITE_USE_MOCK_API=true`; neither the main backend nor a Gemini key is needed in that mode.

### Docker alternative

To run the full stack (backend, frontend, Redis, Inngest, and the runtime API) in containers instead:

```bash
make stack
```

Open:

| URL                                        | Service                                            |
| ------------------------------------------ | -------------------------------------------------- |
| `http://localhost:3000`                  | Research workspace                                 |
| `http://localhost:3000/admin`            | Agent-runtime job list                             |
| `http://localhost:3000/admin/chat`       | Agent-runtime test chat                            |
| `http://localhost:3000/admin/full-flow`  | Competition Analyst → Research → Validation test |
| `http://localhost:3000/admin/validation` | Validation Team submission form                    |
| `http://localhost:3000/admin/research`   | Research Team campaign submission form             |
| `http://localhost:8000/api/health`       | Main backend health check                          |
| `http://localhost:8100/health`           | Agent-runtime health check                         |
| `http://localhost:8288`                  | Inngest dashboard                                  |

To run one runtime team after `make stack`, use the matching admin page:

- **Research Team:** open `http://localhost:3000/admin/research`, review or replace the example dated evidence, and select **Start Research campaign**. This runs the complete Research campaign and automatically invokes the Validation Team for up to two discovery finalists; the browser then opens the job detail page with live status, traces, and results.
- **Validation Team only:** open `http://localhost:3000/admin/validation` and submit a frozen hypothesis when you want to bypass Research and validate one strategy directly.
- **Analyst workflow:** open `http://localhost:3000/admin/chat` to inspect the current standalone Analyst Team.
- **Full Flow test:** open `http://localhost:3000/admin/full-flow` to run the Analyst, Research, and Validation teams from one prompt. This competition demo maps Analyst claims directly into Research evidence, stamps evidence with the run date, and disables the research cutoff check. It demonstrates orchestration only and must not be treated as leakage-safe research.

`admin/research` is a browser route, not a `make` target. These admin pages use the real runtime API even though the containerized research workspace at `/` defaults to mock API mode. Live Research and Validation runs require `GEMINI_API_KEY` and may fetch market data from Yahoo Finance.

## Configuration

The checked-in [.env.example](.env.example) is the source for supported environment variables. The most important settings are:

| Variable                    | Purpose                                                                                    | Default                            |
| --------------------------- | ------------------------------------------------------------------------------------------ | ---------------------------------- |
| `GEMINI_API_KEY`          | Model access for the main backend and Antigravity runtime                                  | empty                              |
| `FRED_API_KEY`            | Economic-data access for the Macro Analyst                                                 | empty                              |
| `GEMINI_BASE_URL`         | OpenAI-compatible Gemini endpoint used by the main backend                                 | Google Generative Language API     |
| `GEMINI_MODEL`            | Main-backend model identifier                                                              | `gemini-3.6-flash`               |
| `GEMINI_TIMEOUT`          | Main-backend model timeout in seconds                                                      | `60`                             |
| `CORS_ORIGINS`            | Browser origins allowed by the APIs                                                        | local frontend origins             |
| `RUNTIME_BACKEND`         | Runtime job store:`memory` or `redis`                                                  | `memory`; Compose uses `redis` |
| `AGENT_BACKEND`           | Agent SDK that runs the analyst team:`antigravity` (Gemini) or `openai` (other models) | `antigravity`                    |
| `AGENT_API_KEY`           | API key for the OpenAI-compatible endpoint (when`AGENT_BACKEND=openai`)                  | empty                              |
| `AGENT_BASE_URL`          | OpenAI-compatible base URL for the`openai` backend                                       | `https://api.k2think.ai/v1`      |
| `AGENT_MODEL`             | Model identifier for the`openai` backend                                                 | empty                              |
| `REDIS_URL`               | Runtime job and trace store                                                                | `redis://localhost:6379/0`       |
| `RUNTIME_SKILLS_DIR`      | Skills directory mounted into the runtime                                                  | `/app/skills`                    |
| `INNGEST_DEV`             | Development or production Inngest mode                                                     | `1`                              |
| `INNGEST_EVENT_KEY`       | Inngest event authentication                                                               | empty; production only             |
| `INNGEST_SIGNING_KEY`     | Inngest request signing                                                                    | empty; production only             |
| `WORKFLOW_IMAGE`          | Per-job agent image                                                                        | `k2-workflow:latest`             |
| `SANDBOX_TIMEOUT_SECONDS` | Runtime job wall-clock limit                                                               | `600`                            |
| `SANDBOX_CONCURRENCY`     | Maximum concurrent sandbox jobs                                                            | `3`                              |

Inngest event and signing keys are required only for production mode. See the [operations guide](docs/backend/operations.md) for the complete runtime and deployment notes.

## Tests

```bash
uv run pytest alpha_agents/tests -q
uv run pytest agent_runtime/tests -q
cd frontend && npm run lint && npm run build
```

## Contributors

- Nguyen Duy Anh Quan
- Pham Quoc Trung
- Nguyen Thanh Thao
- Hoang Khoi Nguyen
- Nguyen Hoang Trung Dung
- Nguyen Tiet Nguyen Khoi
