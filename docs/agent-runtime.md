# Agent Runtime

**Status: current, experimental subsystem.**

`agent_runtime/` is a standalone service for durable Google Antigravity agent
jobs. It powers the frontend's `/admin` pages and is separate from the main
chat, strategy, and backtest path in `alpha_agents/`.

## Team Skeleton

The runtime currently configures one lead trading-analyst Research Planner and
three subagents:

| Agent | Current responsibility |
| --- | --- |
| `news_sentiment_analyst` | Finds recent credible news and assesses sentiment |
| `fundamental_analyst` | Gathers and summarizes recent company fundamentals |
| `market_analyst` | Uses Yahoo Finance to analyze price, volume, volatility, drawdowns, and moving averages |

The Research Planner delegates only to analysts relevant to the request and
synthesizes their findings. Market-only requests receive a market-regime report;
broad requests can combine all three analysts. Standalone sentiment, macro, and
the remaining target-team capabilities are part of the
[target research architecture](design/README.md), but are not all registered in
the runtime today.

The workflow module also has empty Research Team and Validation Team registries
ready for their future subagents. They are not yet connected to the live job
path: `run_team()` continues to run only the Analyst Team and return its plain
text response.

## Execution Flow

```mermaid
sequenceDiagram
    participant UI as Admin UI
    participant API as Runtime API
    participant Store as Redis job store
    participant I as Inngest
    participant D as Docker sandbox
    participant A as Antigravity team

    UI->>API: POST /jobs
    API->>Store: save queued job
    API->>I: agent/job.submitted
    API-->>UI: job_id
    I->>D: start per-job container
    D->>A: run analyst workflow
    A-->>API: stream trace events
    D-->>I: encoded result
    I->>Store: save succeeded or failed result
    UI->>API: GET /jobs/{id} or trace stream
```

In local Docker Compose, Redis stores job records and traces, Inngest handles
durable execution and retries, and `docker-socket-proxy` gives the runtime
limited access to launch the per-job `k2-workflow` image. Sandbox containers do
not receive direct Redis access.

## HTTP Surface

| Endpoint | Purpose |
| --- | --- |
| `POST /jobs` | Submit a job and immediately return its ID |
| `GET /jobs` | List recent jobs |
| `GET /jobs/{job_id}` | Read status and result |
| `GET /jobs/{job_id}/stream` | Stream trace events with server-sent events |
| `/api/inngest` | Inngest function callback endpoint |
| `GET /health` | Liveness check |

## State and Isolation

- `RUNTIME_BACKEND=memory` is useful for isolated tests; Compose selects Redis.
- Inngest is the queue and durable function executor. Redis is the job-status
  and trace system of record.
- Each workflow runs in a fresh Docker container with a timeout and concurrency
  limit.
- Skills under `skills/` are mounted read-only into the runtime service.
- The runtime is experimental and is not yet the execution engine behind the
  main research workspace.

Run it with `make runtime-up`, then open `http://localhost:5173/admin` during
Vite development or `http://localhost:3000/admin` in the full Docker stack.
