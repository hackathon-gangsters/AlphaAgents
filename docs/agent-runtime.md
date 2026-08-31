# Agent Runtime

**Status: current, experimental subsystem.**

`agent_runtime/` is a standalone service for durable Google Antigravity agent
jobs. It powers the frontend's `/admin` pages and is separate from the main
chat, strategy, and backtest path in `alpha_agents/`.

## Available Workflows

The runtime routes jobs to the Analyst, Research, or Validation workflow.
`analyst` remains the default for existing clients. Research and Validation
require the matching typed request; conversation text cannot become executable
strategy input by accident.

### Analyst workflow

The Analyst Team configures one lead trading-analyst Research Planner and three
subagents:

| Agent | Current responsibility |
| --- | --- |
| `news_sentiment_analyst` | Finds recent credible news and assesses sentiment |
| `fundamental_analyst` | Gathers and summarizes recent company fundamentals |
| `market_analyst` | Uses Yahoo Finance to analyze price, volume, volatility, drawdowns, and moving averages |

The Research Planner delegates only to analysts relevant to the request and
synthesizes their findings. Market-only requests receive a market-regime report;
broad requests can combine all three analysts. Standalone sentiment, macro, and
the remaining target-team capabilities are part of the
[research organization architecture](design/README.md), but are not all
registered in the runtime today.

`run_team()` returns this workflow's narrative response in an `analyst_text`
result envelope.

### Validation workflow

Validation jobs supply a typed executable frozen hypothesis and persisted
`as_of_date`. Deterministic code builds a standard four-year experiment,
downloads and freezes one Yahoo Finance snapshot, and runs the baseline,
benchmark, cost stress, delay stress, and two subperiods. Performance, risk,
and robustness investigators then review compact domain-specific evidence in
parallel. A verdict agent produces a constrained judgment and deterministic
code resolves cited evidence paths into report views.

The returned `validation_run` envelope contains the complete experiment,
canonical evidence, three investigator reports, verdict, and compiled report.
See the [Validation Team code and design guide](design/validation-team.md) for
contracts, invariants, source files, and tests.

### Research workflow

Research jobs supply a typed `ResearchJobRequest` containing an `as_of_date`
and a self-contained `ResearchTeamInput`: a question, unchanged analyst
reports, and dated data for every cited evidence ID. The runtime then:

1. derives an eight-year discovery window followed by an untouched four-year
   validation window and rejects evidence beyond the discovery cutoff;
2. asks tool-free typed Thesis and Strategy Researchers for two theses and one
   low/base/high strategy family per thesis;
3. statically validates and dry-runs every strategy configuration, with one
   bounded pre-discovery repair;
4. runs up to six candidates from one discovery snapshot with fixed baseline,
   cost, delay, benchmark, and subperiod experiments;
5. computes deterministic eligibility and diagnostics, then lets a tool-free
   Strategy Selector choose at most one eligible configuration per family;
6. validates the one or two frozen family baselines sequentially, including
   completed sibling configurations as preregistered sensitivity variants; and
7. compiles a deterministic summary that preserves each independent validation
   verdict without ranking or selecting a strategy.

The returned `research_campaign` envelope preserves the windows, theses,
families and hashes, compact discovery results, evidence-cited selection,
family-baseline lineage and variants, complete per-baseline Validation results,
and one terminal campaign outcome. Evidence insufficiency
is represented as a successful typed campaign result; an exhausted agent
response repair fails the runtime job.

See the [Research Team implementation guide](design/research-team.md) for the
full lifecycle, invariants, outcomes, code map, and tests.

## Event Detector

`agent_runtime/detector/` adds three cron-triggered Inngest functions that watch
market conditions and SEC filings for a configured watchlist and emit one
`market/event.detected` event per material change, plus a fourth function that
routes those events into jobs. The router turns one event into an ordinary
`JobSpec` with `workflow_kind=FULL` — the event's headline and measured values
become the research question — and submits it through the same seam `POST /jobs`
uses, so a detector-born campaign runs and renders exactly like a typed one. The
originating event rides along in `JobSpec.params["trigger"]`.

Detection and routing are **two independent switches**, both read from Redis when
the functions wake, so starting and stopping either is an API call rather than a
restart. `DETECTOR_ENABLED` and `ROUTER_ENABLED` are only boot defaults and both
ship disabled. Detection costs one Redis write per event and is safe to leave on;
every routed event runs a full campaign, capped by `ROUTER_MAX_JOBS_PER_DAY` and
`ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY`.

| Scan | Default schedule | Detects |
| --- | --- | --- |
| `detector-scan-price-volume` | `30 21 * * 1-5` | Volatility-normalized daily price moves and volume spikes |
| `detector-scan-earnings` | hourly | A quarter's reported EPS first appearing |
| `detector-scan-filings` | every 15 min | New 8-K, 10-Q, and 10-K accessions on SEC EDGAR |
| `detector-route-event` | on `market/event.detected` | Turns one detection into a full-flow job, subject to the routing switch and budget |

Providers are Yahoo Finance (via the already-pinned `yfinance`) and SEC EDGAR,
so the detector needs no API key. EDGAR requires a descriptive `SEC_USER_AGENT`.

See [Event Detector design](design/event-detector.md) for the rules, thresholds,
dedup layers, and operator commands.

## Execution Flow

```mermaid
sequenceDiagram
    participant UI as Admin UI
    participant API as Runtime API
    participant Store as Redis job store
    participant I as Inngest
    participant D as Docker sandbox
    participant W as Selected workflow

    UI->>API: POST /jobs
    API->>Store: save queued job
    API->>I: agent/job.submitted
    API-->>UI: job_id
    I->>D: start per-job container
    D->>W: run analyst, research, or validation workflow
    W-->>API: stream trace events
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
| `GET /jobs/{job_id}/evidence` | List stored evidence records for a job |
| `GET /detector/status` | Event Detector switch, schedules, watchlist, cursors |
| `POST /detector/start` | Turn automatic detection on |
| `POST /detector/stop` | Turn automatic detection off |
| `POST /detector/scan` | Run one detector scan immediately |
| `GET /detector/events` | Recent detections |
| `DELETE /detector/cursors` | Forget detector watermarks |
| `POST /detector/routing/start` | Let detections start full-flow campaigns |
| `POST /detector/routing/stop` | Stop starting campaigns; keep detecting |
| `GET /detector/routings` | Recent routing decisions, skips included |
| `/api/inngest` | Inngest function callback endpoint |
| `GET /health` | Liveness check |

## State and Isolation

- `RUNTIME_BACKEND=memory` is useful for isolated tests; Compose selects Redis.
- Inngest is the queue and durable function executor. Redis is the job-status
  and trace system of record.
- Each workflow runs in a fresh Docker container with a timeout and concurrency
  limit.
- Research and Validation sandboxes receive the configured workflow network and
  bounded Yahoo timeout/retry controls, but no Redis or Docker credentials.
- Skills under `skills/` are mounted read-only into the runtime service, as is
  `config/` for the Event Detector watchlist.
- The Event Detector keeps its own Redis state alongside the job store: two
  on/off flags, one cursor per detector and symbol, short-lived fired-event keys
  for dedup, per-day and per-symbol campaign counters, and capped lists of recent
  detections and routing decisions.
- The runtime is experimental and is not yet the execution engine behind the
  main research workspace.

Run it with `make runtime-up`, then open `http://localhost:5173/admin` during
Vite development or `http://localhost:3000/admin` in the full Docker stack.
The frontend exposes Analyst jobs, a direct Validation form, a Research campaign
form, typed result inspectors, and shared traces. The Research form validates
dated analyst reports and evidence before submitting the runtime-owned campaign
request. Its result view shows campaign stages, discovery diagnostics, finalist
selection, and nested Validation reports. Compiled evidence views remain labeled
JSON rather than chart, metric-card, and table renderers.
