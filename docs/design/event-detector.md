# Event Detector Design

**Status: implemented in `agent_runtime/detector/`, end to end.**

The runtime is now event-driven: instead of a person typing a research question,
a scheduled watcher notices that something changed, and starts the existing
Analyst → Research → Validation campaign on its own.

Detection and routing are **two independent switches**. Detection costs one
Redis write per event; every routed event runs a full campaign. Both ship off.

## What happens when an event fires

1. A cron scan finds that NVDA fell 4.6% — a 3.2-sigma move.
2. It claims the id `price_move:NVDA:2026-08-28`, so no later scan repeats it.
3. It records the event in Redis, readable at `GET /detector/events`.
4. It sends one `market/event.detected` event to Inngest.
5. `route_detected_event` wakes, checks the routing switch and the budget, turns
   the event into a `JobSpec` with `workflow_kind=FULL`, and submits it through
   the same seam `POST /jobs` uses.
6. `run_agent_workflow` runs it — Analyst, Research, Validation — exactly as if
   a person had asked.

With routing **off** (the default), step 5 records a `routing_disabled` decision
and stops. Detection keeps accumulating events, so you can leave the detector
running for a week and read `GET /detector/events` to see what it *would* have
triggered before allowing it to spend anything.

### Why the event becomes a prompt, not a new agent path

The event carries exact measured numbers. A deterministic template turns them
into the prompt a person would have typed:

```
NVDA fell 10.36% on 2026-08-28, a 3.7-sigma move against its 20-session volatility.

Detected automatically by the market-event monitor on 2026-08-28
(source: Yahoo Finance via yfinance). Measured values:
- session: 2026-08-28
- close: 118.42
- prev close: 132.1
- return pct: -10.36
- z score: -3.69

What explains this move, and is there a tradeable signal in NVDA worth researching?
```

That prompt becomes `JobSpec.message`, and the full event rides in
`JobSpec.params["trigger"]` as provenance. **No existing agent, prompt, or team
changed.** The Analyst orchestrator already reads a research question and picks
the analysts it needs; a detector-born campaign gives it one.

Two designs were rejected:

- **An LLM to phrase the prompt.** It could only rewrite numbers the detector
  already measured exactly — losing precision, adding latency and cost, and
  putting a model failure in front of every campaign. The orchestrator that
  reads the prompt is already a model; interpretation is its job.
- **Teaching the orchestrator about events.** That would couple the Analyst Team
  to the detector and duplicate the analyst-selection it already performs.

## The seam

`POST /jobs` is not the pipeline's entry point. The entry point is the Inngest
event `agent/job.submitted`. The HTTP route is only one producer of it
([routes.py:33-42](../../agent_runtime/api/job_submission/routes.py#L33-L42)):

```python
record = JobRecord(spec=spec, status=JobStatus.QUEUED)
await backend.store.create(record)
await inngest_client.send(
    inngest.Event(name=EVENT_JOB_SUBMITTED, data={"job_id": record.job_id})
)
```

`run_agent_workflow` ([agent_workflow.py:33-42](../../agent_runtime/inngest_function/agent_workflow.py#L33-L42))
consumes that event and knows nothing about who sent it. The router is simply a
**second producer of the same event**, going through the shared
`submit_spec` helper the HTTP route now also uses, so the two cannot drift.

The detector itself never produces `agent/job.submitted`. It produces
`market/event.detected`, and the gap between the two events is exactly where the
routing decision lives — which is what lets routing be switched off while
detection keeps running.

Everything downstream is untouched:

| Component | Change |
| --- | --- |
| `workflow/base.py` dispatcher | none |
| Analyst / Research / Validation teams | none |
| `sandbox_runner.py`, `workflow_runner.py` | none |
| Job store, trace store, evidence store | none |
| `GET /jobs/{id}`, SSE `/jobs/{id}/stream` | none |
| Frontend job list and job detail | none — detector-born jobs appear like any other |
| `pyproject.toml` dependencies | none — `yfinance`, `pandas`, `httpx`, `redis` already present |

The only edits to existing files are **additive**: new constants, appending the
detector's functions to the served `functions` list, one router include, and
extracting `POST /jobs`'s two-line body into the shared `submit_spec` helper.

## Architecture

```mermaid
flowchart TB
    subgraph ED[Event Detector — new module]
        direction TB
        CR[["Inngest cron triggers"]]
        PV[scan_price_volume<br/>after US close]
        EA[scan_earnings<br/>hourly]
        FI[scan_filings<br/>every 15 min]
        PR[(providers:<br/>yfinance bars,<br/>earnings dates,<br/>SEC EDGAR)]
        ST[(Redis cursors<br/>+ fired-event keys)]
        DT[[detector rules]]
        CR --> PV & EA & FI
        PV & EA & FI --> PR --> DT
        DT <--> ST
    end

    DE([market/event.detected])

    subgraph RT[Router]
        direction TB
        RO[route_detected_event]
        BG[[routing switch<br/>+ severity + budget gate]]
        MP[[event → JobSpec<br/>workflow_kind=FULL]]
        RO --> BG --> MP
    end

    JS([agent/job.submitted])

    subgraph EX[Existing runtime — unchanged]
        direction TB
        RW[run_agent_workflow]
        SB[[per-job Docker sandbox]]
        AT[Analyst Team]
        RE[Research Team]
        VA[Validation Team]
        RW --> SB --> AT --> RE --> VA
    end

    U[User via POST /jobs]

    DT --> DE --> RO
    MP --> JS
    U --> JS
    JS --> RW
```

The user path and the detector path converge on `agent/job.submitted`. A
detector-born job is indistinguishable downstream except for the provenance in
`JobSpec.params["trigger"]`.

Detection and routing are deliberately **two** Inngest functions rather than
one. Detection answers "what changed?"; routing answers "what should happen
next?". Splitting them is what lets routing be switched off while detection runs,
lets the router later become an LLM coordinator without touching any detector,
lets a synthetic `market/event.detected` event drive an end-to-end test with no
network, and makes the Inngest event log an audit trail for both questions
independently.

## Module layout — as built

```
agent_runtime/detector/
    models.py              # DetectedEvent, EventKind, WatchItem, Watchlist, ScanSummary
    config.py              # watchlist + thresholds + cron schedules from env
    state.py               # DetectorState: the on/off switch, cursors, dedup
    providers/
        bars.py            # batched daily OHLCV pull (one call per scan)
        earnings.py        # earnings calendar / reported EPS
        edgar.py           # SEC submissions feed + ticker→CIK map
    detectors/             # pure rules: data + cursor -> DetectionOutcome
        base.py
        price_move.py
        volume_spike.py
        earnings_release.py
        filing_published.py
    scans.py               # providers -> rules -> dedup, per scan
    router.py              # DetectedEvent -> JobSpec (deterministic)
    functions.py           # three Inngest scan functions + route_detected_event

agent_runtime/api/detector/            # detection + routing control surface
agent_runtime/api/job_submission/service.py   # shared submit seam (both producers)
```

Four layers, each testable without the one above it: rules are pure functions,
`scans.py` takes injected providers, `functions.py` adds only the Inngest
trigger and the on/off gate, and the API is a thin control surface. `providers/`
follows the existing convention of returning data or an error rather than
raising, the same shape the analyst tools already use
([market_tools.py:24](../../agent_runtime/workflow/analyst/utils/market_tools.py#L24)).

`router.py` holds no I/O: it is a pure `DetectedEvent -> JobSpec` mapping, so
what an event becomes is asserted directly in tests with no Inngest, no Redis,
and no model call.

## Contracts

The cross-boundary message is `DetectedEvent`. It is the detector's only
output and the router's only input.

```python
class EventKind(str, Enum):
    PRICE_MOVE = "price_move"
    VOLUME_SPIKE = "volume_spike"
    EARNINGS_RELEASE = "earnings_release"
    FILING_PUBLISHED = "filing_published"


class DetectedEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str          # stable, deterministic — the dedup key
    kind: EventKind
    symbol: str
    observed_at: datetime  # when the detector saw it
    event_date: date       # the session or filing date the event belongs to
    severity: float        # 0..1, normalized within kind; drives ranking
    headline: str          # one line, human and LLM readable
    data: dict             # kind-specific measured values
    source: str            # provider attribution
```

`event_id` is derived, never random, so the same underlying change always
produces the same id:

```python
event_id = f"{kind.value}:{symbol}:{event_date.isoformat()}"          # market events
event_id = f"filing_published:{symbol}:{accession_number}"            # filings
```

`data` carries exactly the numbers a router and the downstream analysts would need,
in the same spirit as `ResearchEvidence.data`: values and measurement context,
no raw provider payloads.

```jsonc
// price_move
{"close": 118.42, "prev_close": 132.10, "return_pct": -10.36,
 "sigma_20d_pct": 2.81, "z_score": -3.69, "session": "2026-08-28"}

// volume_spike
{"volume": 184_200_000, "median_volume_20d": 41_500_000,
 "ratio": 4.44, "session": "2026-08-28"}

// earnings_release
{"period_end": "2026-06-30", "eps_estimate": 1.42, "eps_actual": 1.71,
 "surprise_pct": 20.4, "call_time": "after_market"}

// filing_published
{"form": "8-K", "accession_number": "0000320193-26-000081",
 "filing_date": "2026-08-29", "acceptance_datetime": "2026-08-29T16:31:04-04:00",
 "items": ["2.02", "9.01"],
 "primary_document_url": "https://www.sec.gov/Archives/edgar/data/320193/..."}
```

## Detectors

### Large daily price move

A fixed percentage threshold is the wrong rule across a mixed watchlist: a 3%
day is unremarkable for NVDA and a five-sigma event for KO. Normalize by the
symbol's own recent volatility, with an absolute floor so low-volatility names
do not fire on noise.

```
r_t      = close_t / close_{t-1} - 1
sigma_20 = stdev(daily log returns over the trailing 20 sessions)
z        = r_t / sigma_20

fire when |z| >= 3.0 AND |r_t| >= 0.02
severity = min(|z| / 6.0, 1.0)
```

### Volume spike

```
ratio = volume_t / median(volume over the trailing 20 sessions, excluding t)

fire when ratio >= 3.0 AND volume_t >= 100_000
severity = min(ratio / 10.0, 1.0)
```

Median rather than mean, so a spike last week does not suppress a spike today.
The absolute floor skips illiquid symbols where the ratio is meaningless.

Price move and volume spike read the **same** daily-bar pull, so one batched
provider call per scan serves both. When both fire for one symbol on one
session, the router coalesces them into a single job (see Routing).

### Earnings released

An edge trigger, not a date check. Poll the earnings calendar and fire when a
row's reported EPS transitions from absent to present. This fires on the
*release*, not on the scheduled date, so it is correct when a company moves or
delays its call.

Cursor state: the set of `(symbol, period_end)` pairs already reported.

### Company filing published

Poll the SEC submissions feed per watched CIK and fire on any accession number
not already in the cursor. Watch forms `8-K`, `10-Q`, `10-K` by default;
`4`, `SC 13D`, `SC 13G` are configurable additions.

Cursor state: the set of accession numbers already seen per CIK, plus the
newest `acceptanceDateTime` so a cold start does not replay history.

Severity by form: `8-K` 0.7 (an 8-K exists *because* something happened),
`10-Q` 0.5, `10-K` 0.6, others 0.3.

## APIs and providers

**The recommendation is that phase 1 needs zero new API keys.** Everything the
four detectors require is already available through dependencies the repo pins
today.

| Need | Recommended provider | Key? | Why |
| --- | --- | --- | --- |
| Daily OHLCV for price move + volume spike | **`yfinance`** (already pinned at 1.1.0) | no | `yf.download(symbols, period="3mo", interval="1d", group_by="ticker")` batches the whole watchlist in one call. Same provider the Market Analyst and the backtest engine already use, so the detector and the analysis it triggers cannot disagree about the numbers. |
| Earnings release + reported EPS | **`yfinance`** `Ticker.get_earnings_dates()` | no | Returns EPS estimate, reported EPS, and surprise %. The null→non-null transition is exactly the edge trigger needed. |
| Company filings | **SEC EDGAR** `data.sec.gov` | no | Official, free, keyless, and genuinely near-real-time. This is the strongest of the four sources. |
| Ticker → CIK mapping | `https://www.sec.gov/files/company_tickers.json` | no | Cache once per day. |

### SEC EDGAR specifics

- Per-company: `https://data.sec.gov/submissions/CIK{cik:010d}.json` →
  `filings.recent` holds parallel arrays of `form`, `accessionNumber`,
  `filingDate`, `reportDate`, `acceptanceDateTime`, `primaryDocument`, `items`.
- **The window must bound *matching* filings, not feed entries.** JPM puts
  ~2,700 structured-note prospectuses (`424B2`) ahead of its most recent 8-K, so
  reading "the last 40 entries" finds nothing for a prolific filer. The whole
  feed downloads in one request either way (4.6 MB, ~0.2 s for JPM), so scan all
  of it in memory and stop at a 90-day horizon — the feed is sorted newest-first,
  which makes that a safe early exit.
- Cross-company firehose (useful if the watchlist grows past ~50 names):
  `https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&output=atom`
- **A descriptive `User-Agent` header is mandatory** — `AlphaAgents/0.1
  <contact email>`. Requests without one are blocked. Rate limit is 10
  requests/second; the detector should stay well under it.
- Document URLs:
  `https://www.sec.gov/Archives/edgar/data/{cik}/{accession_no_dashes}/{primaryDocument}`

Add `SEC_USER_AGENT` to `.env.example`. It is not a secret and does not belong
in `SECRET_KEYS`.

### Optional: one key worth adding

If yfinance's rate limiting becomes a problem during the demo — it is an
unofficial scraper and it does throttle — add **exactly one** key rather than
several:

| Provider | Free tier shape | What it buys you |
| --- | --- | --- |
| **Finnhub** (recommended) | generous per-minute request budget on a free key | Clean date-ranged `/calendar/earnings`, company news, and quotes in one key. Directly replaces the flakiest of the yfinance paths. |
| **Alpaca Market Data** | free with an account; IEX real-time plus multi-year historical bars | Batched multi-symbol bars, and a **websocket stream** — the only option here that makes the detector genuinely push-based instead of polled. Worth it if you want to demo real-time rather than scheduled detection. |
| Polygon.io | free tier is EOD-only and rate-capped; paid tier is unlimited | Best data quality, but the free tier is not better than yfinance for this. |
| Alpha Vantage | ~25 requests/day free | Too tight for a watchlist scan. Not recommended. |

Deliberately **not** recommended for phase 1: news APIs (Marketaux, NewsAPI,
Benzinga). The News Analyst already retrieves news
([news_tools.py](../../agent_runtime/workflow/analyst/utils/news_tools.py)); news
is context the analysts gather *after* a trigger, not a trigger itself. Adding a
news detector before the price/earnings/filing ones would multiply the false
positive rate for no gain.

Free-tier limits change; confirm the current numbers before committing.

## Routing — implemented

Every detected event maps to `WorkflowKind.FULL` with a templated research
question: the event's `headline` and `data` become the prompt a person would
otherwise have typed. Deterministic, so it costs nothing and cannot fail.

Every prompt has the same three parts, built in
[`router.py`](../../agent_runtime/detector/router.py): the event's `headline`,
its measured values as a fact block, then the question its kind provokes.

| Event kind | Question appended |
| --- | --- |
| `price_move` | "What explains this move, and is there a tradeable signal in {symbol} worth researching?" |
| `volume_spike` | "What is driving the unusual participation in {symbol}, and does the pattern support a strategy worth researching?" |
| `earnings_release` | "How should this change the view on {symbol}, and is there a tradeable signal worth researching?" |
| `filing_published` | "What material information does this filing contain, and does it change the investment case for {symbol}?" |

The fact block is the event's `data` verbatim, minus two fields that restate the
headline or address a reader rather than an analyst. Every value the detector
measured reaches the Analyst Team exactly as measured.

When `price_move` and `volume_spike` fire for the same symbol and session, only
the first starts a campaign — a large move on heavy volume is one market event,
not two. The detector emits both as separate `market/event.detected` events;
coalescing happens in the router, and falls out of the
`ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY` guard rather than needing its own rule. The
second event is recorded as `capped`, so the suppression is visible rather than
silent.

### Where an LLM could still go

Not in phrasing the prompt — the numbers are already exact, and an LLM there can
only lose precision while adding a failure mode before every campaign. The place
a model would genuinely add something is **triage**: deciding whether an event
deserves a campaign at all.

That is currently done deterministically, by `ROUTER_MIN_SEVERITY` and the two
budget caps. Deterministic guards are the right tool for the safety-critical
part — they are predictable and cannot hallucinate a reason to spend. A model
would be a *quality* improvement on top: distinguishing a 3-sigma move that
matters from one that does not.

If you want it, it slots in at exactly one place — between the severity gate and
`_claim_and_submit` in `detector/functions.py` — returning a typed decision:

```python
class RoutingDecision(BaseModel):
    action: Literal["run_campaign", "skip"]
    research_question: str | None
    rationale: str
```

Make it **fail closed to the current deterministic path**: any malformed or
timed-out response falls through to today's behavior, so a bad model call can
never silently stop the pipeline. Worth revisiting after a week of real
`GET /detector/routings` output — that data is the input to the decision.

### Other routing options, if the single FULL path proves too blunt

Three, in ascending order of cost:

**(a) A wider deterministic table.** Extend the table above with a
`workflow_kind` column and an analyst-subset hint: a filing routes to
fundamental + news only; a volume spike routes to market + sentiment only.
Cheap, testable, and completely predictable. No LLM call, no new failure mode.

**(b) Prompt-level routing — already in effect.** The Analyst orchestrator
selects the relevant analysts from the question
([analyst-team.md](analyst-team.md)). The event's structured `data` is already
in the prompt, so the existing orchestrator is doing exactly the selection it was
designed for. This was free, and it may make (a) and (c) unnecessary.

**(c) An LLM Coordinator agent.** A small, narrow Gemini call between detection
and submission that reads the `DetectedEvent` plus compact market context and
returns a typed decision:

```python
class RoutingDecision(BaseModel):
    action: Literal["run_campaign", "run_analyst_only", "skip"]
    workflow_kind: WorkflowKind | None
    research_question: str | None
    analyst_hint: tuple[str, ...]
    priority: float
    rationale: str
```

This is the option that actually matches the "smart coordinator deciding what
needs to happen next" framing, and `"skip"` as a first-class outcome is its real
value — a coordinator that can decline to spend a campaign on a meaningless
3-sigma move in a thin name is more useful than one that always runs.

If you take (c), make it **fail closed to (a)**: any malformed or timed-out
coordinator response falls back to the deterministic table, so a bad LLM call
can never silently stop the pipeline.

Recommendation: ship (b) with phase 1 since it costs a prompt string, then
decide between (a) and (c) once you have seen real detector output for a week.

## State, idempotency, and dedup

Three independent layers, because a detector that fires twice on the same event
burns a full campaign.

1. **Inngest event idempotency.** `inngest.Event` accepts an `id` field; set it
   to `DetectedEvent.event_id`. Inngest deduplicates sends by that id, which
   covers cron overlap and function retries for free.
2. **Redis cursors** (`DetectorStateStore`). Per-detector, per-symbol
   watermarks — last session processed, last accession number seen, reported
   earnings periods. These make each scan a delta rather than a full replay,
   and give a cold start something to anchor to.
3. **A fired-event key** with a TTL, checked before send. Belt and braces for
   the case where Inngest's dedup window has expired but the underlying event
   has not changed.

New Redis keys, following the existing prefix convention in
[constants.py](../../agent_runtime/constants.py):

```python
DETECTOR_CURSOR_PREFIX = "alphaagent:runtime:detector:cursor:"
DETECTOR_FIRED_PREFIX  = "alphaagent:runtime:detector:fired:"
DETECTOR_TTL_SECONDS   = 7 * 86_400
```

**Cold start rule:** on the first scan for a symbol, record the cursor and fire
nothing. Otherwise the first run replays three months of history as live events
and submits dozens of campaigns at once.

## Budget and throttle

This is the failure mode that matters most in practice, and it is why routing is
a separate switch. `SANDBOX_CONCURRENCY`
is 3 and each `FULL` job runs several Gemini agents plus backtests. A 50-symbol
watchlist on a volatile day can easily produce 15 events, and nothing in the
current runtime stops all 15 from becoming campaigns.

Four guards on `route_detected_event`:

| Guard | Default | What it stops |
| --- | --- | --- |
| `ROUTER_ENABLED` | off | Anything at all. Detection runs; nothing is spent. |
| `inngest.Concurrency(limit=1)` | — | Two events racing the budget counters, and a burst wider than the sandbox pool. |
| `ROUTER_MIN_SEVERITY` | `0.0` | Low-conviction events. `0.0` routes everything the detector deemed material — its thresholds are already the materiality filter. Raise this first if cost bites. |
| `ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY` | `1` | Repeat campaigns on one name; also what coalesces a price move and a volume spike into one. |
| `ROUTER_MAX_JOBS_PER_DAY` | `20` | A market-wide day. Hard stop. |

Both counters are `INCR`-then-compare, so the check and the claim are one atomic
step, and both live inside the same memoized Inngest step as the submission —
an Inngest retry cannot claim a second slot or start a second campaign.

`DETECTOR_ENABLED` and `ROUTER_ENABLED` both default to **false**. Detection and
spending must each be switched on explicitly, so nobody's local stack starts
billed campaigns overnight by accident.

## Configuration

Watchlist as a mounted YAML file, following the `skills/` bind-mount pattern
already used by `runtime-api`:

```yaml
# config/watchlist.yaml
symbols:
  - symbol: AAPL
    cik: "0000320193"
    detectors: [price_move, volume_spike, earnings_release, filing_published]
  - symbol: NVDA
    cik: "0001045810"
  - symbol: SPY
    detectors: [price_move, volume_spike]   # ETF: no earnings, no filings
defaults:
  detectors: [price_move, volume_spike, earnings_release, filing_published]
```

`cik` is optional — resolve it from the SEC ticker map and cache it — but
pinning it in the file makes the demo deterministic and offline-friendly.

New environment variables, all with safe defaults:

```
DETECTOR_ENABLED=0
DETECTOR_WATCHLIST=/app/config/watchlist.yaml
DETECTOR_CRON_PRICE_VOLUME=30 21 * * 1-5     # 21:30 UTC ≈ 17:30 ET, after close
DETECTOR_CRON_EARNINGS=0 * * * *
DETECTOR_CRON_FILINGS=*/15 * * * *
DETECTOR_PRICE_SIGMA=3.0
DETECTOR_PRICE_FLOOR_PCT=2.0
DETECTOR_VOLUME_RATIO=3.0
DETECTOR_MAX_JOBS_PER_SCAN=3
DETECTOR_MAX_JOBS_PER_DAY=20
SEC_USER_AGENT=AlphaAgents/0.1 you@example.com
```

Cron schedules live in config rather than in the decorator so a demo can be
retuned without a rebuild. `inngest.TriggerCron` also accepts `jitter`, which is
worth setting on the filings scan.

## Exact integration points

Five touches. Four are additive; one is a small refactor.

**1. `agent_runtime/constants.py`** — additive only. New event name, Redis
prefixes, env-var names, defaults:

```python
EVENT_MARKET_DETECTED = "market/event.detected"
```

**2. `agent_runtime/inngest_function/__init__.py`** — three lines:

```python
from agent_runtime.detector.functions import functions as detector_functions

functions = [run_agent_workflow, *detector_functions]
```

Inngest picks the new functions up on its next sync; nothing else registers them.

**3. `agent_runtime/api/app.py`** — one import and one `include_router` for the
detector control API.

**4. `docker-compose*.yml`** — mount `./config:/app/config:ro` on `runtime-api`
next to the existing skills mount, in all three compose files.

**5. `agent_runtime/api/job_submission/routes.py`** — the one refactor: extract
the two-line submit body into `service.py` so the HTTP route and the router
cannot drift:

```python
# agent_runtime/api/job_submission/service.py
async def submit_spec(spec: JobSpec) -> JobRecord:
    record = JobRecord(spec=spec, status=JobStatus.QUEUED)
    await backend.store.create(record)
    await inngest_client.send(
        inngest.Event(name=EVENT_JOB_SUBMITTED, data={"job_id": record.job_id})
    )
    return record
```

`POST /jobs` becomes `return await submit_spec(spec)`. The router calls the same
function. This is the only existing code that moves.

**Provenance — no schema change required.** `JobSpec.params` is already a
free-form `dict` ([models.py:83](../../agent_runtime/models.py#L83)). The router
writes:

```python
params={"trigger": detected_event.model_dump(mode="json")}
```

It round-trips through Redis, through `K2_JOB_INPUT` into the sandbox, and back
out in `GET /jobs/{id}` with zero model changes. If the frontend later wants to
render "why did this job run?" as a first-class panel, promote it to a typed
`trigger: TriggerContext | None = None` field on `JobSpec` — but that is a
follow-up, not a prerequisite.

Frontend needs **no** change: detector-triggered jobs appear in the `/admin` job
list under session `event-detector:<SYMBOL>` and open in the existing job detail
view with full trace and evidence. An `/admin/events` console showing recent
detections and which ones were routed is a nice-to-have, not part of the minimal
path.

## Failure modes

| Failure | Handling |
| --- | --- |
| Provider down or rate-limited | The scan logs and returns zero events. Cursors are **not** advanced, so the next scan retries the same window. Never advance a cursor on a failed fetch. |
| Cold start replays history | Fire nothing on a symbol's first scan; record the cursor only. |
| Detector storm on a market-wide selloff | Severity ranking plus `DETECTOR_MAX_JOBS_PER_SCAN` and the daily cap. |
| Duplicate submission | Three layers: Inngest event `id`, Redis cursor, Redis fired-key TTL. |
| Cron overlap on a slow scan | Inngest `singleton`/`concurrency: 1` per scan function. |
| Bad symbol or missing CIK | Skip that watchlist entry, log it, continue the scan. One broken row must not abort the batch. |
| Downstream campaign fails | Not reachable today. Once routing exists: already handled — `execute_job` records `FAILED` on the record, and the detector does not retry the campaign. |
| Weekend / holiday scans | Trading-day guard: if the newest bar's date equals the last processed session, exit early. This also handles half-days without a market calendar dependency. |

## Testing

100 tests, all offline. The layering makes this straightforward: the rules and
the router are pure functions, `scans.py` takes injected providers, and only
`functions.py` touches Inngest.

- **Detector rules** — pure functions over a fixture `DataFrame`. Assert that a
  3.2-sigma move fires and a 2.8-sigma move does not; that a volume ratio of
  3.1 fires and 2.9 does not; that the null→non-null EPS transition fires
  exactly once.
- **Cursor and dedup** — `fakeredis` is already a dev dependency. Assert that
  running the same scan twice emits events once, and that a failed fetch leaves
  the cursor unmoved.
- **Router** — construct a `DetectedEvent` directly and assert the resulting
  `JobSpec`: `workflow_kind=FULL`, the measured values present in the prompt
  verbatim, `params.trigger` surviving a JSON round-trip. Every `EventKind` is
  parametrized, so adding one cannot silently yield an empty prompt.
- **Budget guards** — the routing switch, severity floor, per-symbol coalescing,
  and daily cap each asserted against a fake submit.
- **Providers** — stubbed responses covering the shapes that are easy to get
  quietly wrong: all three `yf.download` column layouts, yfinance's renamed
  earnings columns, and the EDGAR feed window (including a regression test for
  the prolific-filer bug above).
- **Inngest gating** — a fake `ctx` drives the on/off switch, manual-scan
  routing, and publication with the derived `event_id`.
- **Once routing exists**, send a synthetic `market/event.detected` at the
  Inngest dev server and assert a `JobRecord` appears — the entire autonomous
  path with no provider dependency, which is what you want during a live demo.

## Operating it

The scan functions are registered with Inngest unconditionally and check a Redis
switch when they wake. Starting and stopping is therefore an API call, not a
restart, and the choice survives one. `DETECTOR_ENABLED` is only the boot
default, used until an operator decides; it ships as `0` so nothing scans
unattended by accident.

```bash
make stack                       # or: make runtime-up

# Detection — cheap, safe to leave on
make detector-status             # both switches, config, cursors, recent events
make detector-start              # begin automatic scanning
make detector-stop               # stop it; cursors are kept
make detector-scan SCAN=price_volume   # run one scan now, without waiting for cron
make detector-events             # recent detections
make detector-reset              # forget watermarks, re-arming a cold start

# Routing — the expensive switch: each event becomes a full campaign
make routing-start               # let detections start campaigns
make routing-stop                # stop starting campaigns; keep detecting
make routing-status              # recent routing decisions, skips included
```

Recommended order: run detection alone first. `make detector-start`, leave it a
few days, and read `make detector-events`. That tells you what routing would
have cost before you turn it on.

Each target is a thin `curl` at the runtime API, so the same thing works
directly:

| Route | Purpose |
| --- | --- |
| `GET /detector/status` | switch, schedules, thresholds, watchlist, cursors, recent events |
| `POST /detector/start` | turn automatic scanning on |
| `POST /detector/stop` | turn it off; scheduled scans then return immediately |
| `POST /detector/scan?scan=<name>&force=true` | run one scan now |
| `GET /detector/events` | recent detections |
| `DELETE /detector/cursors` | forget watermarks |
| `POST /detector/routing/start` | let detections start full-flow campaigns |
| `POST /detector/routing/stop` | stop starting campaigns; keep detecting |
| `GET /detector/routings` | recent routing decisions, skips included |

**The first scan of a symbol emits nothing.** It seeds the cursor and stops,
because otherwise a cold start would replay months of history as live events.
Detections begin on the scan after that. `make detector-scan` twice is the
fastest way to see the detector actually fire.

`force=true` runs a scan while automatic scanning is stopped, so a scan can be
tested without switching the schedule on. Without it, stopped means stopped for
manual runs too. It does **not** bypass the routing switch — a forced scan with
routing off still starts no campaigns.

Every routing decision is recorded, skips included. A run of `capped` in
`GET /detector/routings` is how you learn the budget stopped a busy day, rather
than that detection broke.

Trade-off worth knowing: because registration is unconditional, a stopped
detector still wakes on schedule to return `{"status": "disabled"}`. That is
cheap, and it makes "it is off" visible in the Inngest dashboard rather than
silent.

## What is built

The complete loop: four detectors, three cron scans, the deterministic router,
two independent switches, the budget guards, the operator API, cursors and
three-layer dedup, and 100 tests. No new API keys and no new Python
dependencies were needed, and no existing agent, prompt, or team changed.

Verified end to end on live market data: a cold-start scan seeds cursors
silently, the next session's scan detects three events, routing off records
three `routing_disabled` decisions and creates no jobs, routing on creates two
queued `FULL` jobs — the third coalesced into the first because it was the same
symbol on the same session.

Not built: the `/admin/events` console. Detections and routing decisions are
readable through `GET /detector/events`, `GET /detector/routings`, the job list,
and the Inngest dashboard.

## Open questions for the team

1. **Watchlist scope.** `config/watchlist.yaml` currently pins seven names.
   Keep a hand-curated list, or derive it — an index constituent file, or
   symbols mentioned in prior campaigns?
2. **Push or poll.** Scheduled polling is simpler and demos fine. A websocket
   feed (Alpaca) is a stronger "event-driven" story but adds a long-lived
   connection the current architecture has nowhere to put.
3. **Does a detected event deserve a full campaign?** A `FULL` run is
   expensive. Is `WorkflowKind.ANALYST` — evidence gathered, no strategy — the
   right response to a routine 8-K, with the full campaign reserved for
   higher-severity events?
4. **Where does routing live?** A separate coordinator module, or the existing
   Research Planner given richer input? This is the phase-2 decision, and
   option (b) above may settle it for free.
5. **Cutoff enforcement.** `/admin/full-flow` disables the evidence-cutoff check
   ([README.md](README.md)). Detector events are genuinely live, so a
   detector-triggered campaign is *legitimately* as-of-today — which makes this
   the natural place to restore proper cutoff handling rather than bypass it.
