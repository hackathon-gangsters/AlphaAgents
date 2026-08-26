# Alpha Agents Backend

Backend service for chat-driven quant workflows. This README now covers the
backend runtime end-to-end across:

- `alpha_agents/agent/`
- `alpha_agents/api/`
- `alpha_agents/tools/`
- `alpha_agents/data/`
- `alpha_agents/backtest/`
- `alpha_agents/analysis/`

## Scope

- FastAPI endpoints for REST + WebSocket chat.
- Agent orchestration around Gemini via LangChain's OpenAI-compatible client.
- Intent-based prompt routing and tool-calling loop control.
- Typed API schemas and streaming event contracts.
- Timeline entries generated on the backend and returned in artifact payloads.
- Data access/query computation over Parquet + metadata.
- Strategy planning/code generation and portfolio backtesting engine.

## Folder Overview

### `alpha_agents/api/`

- `api/app.py`
  - FastAPI app setup, CORS config, router registration.
  - Registers:
    - `POST /api/chat`
    - `GET /api/health`
    - `POST /api/run-strategy`
    - `POST /api/run-analysis`
    - `WS /api/chat/ws`
- `api/routes/chat.py`
  - Primary synchronous chat endpoint.
  - Delegates to `ValidationTeamAgent.chat(...)`.
- `api/routes/chat_ws.py`
  - WebSocket endpoint that streams events from `ValidationTeamAgent.chat_stream(...)`.
- `api/routes/run_strategy.py`
  - Direct backtest execution endpoint (bypasses LLM chat loop).
  - Returns backtest artifact wrapped in `ChatResponse`.
- `api/routes/health.py`
  - Liveness endpoint.
- `api/schemas.py`
  - Request/response models, artifact envelope, and stream event types.

### `alpha_agents/agent/`

- `agent/orchestrator.py`
  - Main orchestrator (`ValidationTeamAgent`) for both sync and streaming chat flows.
  - Responsibilities:
    1. classify intent
    2. run the tool loop (structured calls or the legacy `FN_CALL=True` format)
    3. enforce `get_price_summary` for `data_exploration` before final narrative
    4. capture tool-owned artifacts and attach timeline entries
- `agent/prompts.py`
  - Intent classification prompt.
  - System prompts for:
    - `data_exploration`
    - `strategy_plan`
    - `backtest`
    - `advisor`
    - `post_backtest_analysis`
    - `general`
  - Code-generation prompt template used by strategy tooling.
- `agent/utils.py`
  - Tool schema conversion to OpenAI function format.
  - Legacy text-form `FN_CALL` parser.
  - Tool execution helpers.
  - Retry wrappers for invoke/async invoke/stream.
  - Artifact parsing helper (`build_artifact_from_json`).
- `agent/timeline.py`
  - Minimal recorder utility for timeline entries.
- `agent/constants.py`
  - Agent loop/retry constants.

### `alpha_agents/tools/`

- `tools/__init__.py`
  - Tool registry (`ALL_TOOLS`) consumed by `agent/utils.py`.
- `tools/data_tools.py`
  - Data exploration tools:
    - `get_available_filters`
    - `get_symbols`
    - `get_price_summary`
  - `get_price_summary` resolves symbol universe and returns the full
    exploration payload JSON used for frontend artifacts.
- `tools/backtest_tools.py`
  - Strategy/backtest tools:
    - `plan_strategy` (generate + validate + dry-run strategy code)
    - `run_backtest` (run simulation and return full backtest payload)

### `alpha_agents/data/`

- `data/query.py`
  - DuckDB-backed query wrapper over:
    - partitioned prices parquet (`PARQUET_GLOB`)
    - symbols metadata CSV (`SYMBOLS_CSV`)
  - Query helpers:
    - `get_bars`
    - `search_symbols`
    - `get_sectors`
    - `get_industries`
  - Feature computation for exploration artifact payload:
    - `metrics`
    - `priceTrend`
    - `returnsDistribution`
    - `volatilitySeries`
    - `topMovers`
  - `compact_exploration_context(...)` used by the agent to pass compact
    context back to the LLM after tool execution.

### `alpha_agents/backtest/`

- `backtest/models.py`
  - Typed models for strategy config, trades, equity/drawdown series, and
    metrics (`BacktestResult`).
- `backtest/engine.py`
  - Core day-by-day long/short simulation engine (`BacktestEngine`):
    - loads bars from `DataQueryWrapper`
    - executes generated signal code per symbol
    - applies buy/sell logic, fees, fill timing, and max positions
    - computes equity curve, drawdown, and summary metrics
- `backtest/utils.py`
  - Price lookup/fill helpers, allocation logic, drawdown and metrics
    calculations.
- `backtest/sandbox.py`
  - Strategy code safety checks:
    - AST validation (forbidden imports/calls, required function signature)
    - restricted execution namespace
    - output validation (`BUY | SELL | HOLD`, length/type constraints)
- `backtest/codegen.py`
  - LLM-driven signal code generation with self-healing retries:
    - generate code
    - validate AST
    - dry-run with sample data
    - retry with error feedback if needed
- `backtest/results.py`
  - Maps `BacktestResult` to frontend payload shape (`build_backtest_payload`).

### `alpha_agents/analysis/`

- `analysis/store.py`
  - Holds session-scoped tables, metrics, charts, and analysis artifacts.
- `analysis/executors.py`
  - Runs deterministic attribution, drawdown, cost, and robustness diagnostics.
- `analysis/pipeline.py`
  - Coordinates model-assisted evidence collection, outlining, narrative, and
    report compilation after a backtest.
- `analysis/notebook.py` and `analysis/report.py`
  - Build the structured notebook/report artifact rendered by the frontend.

## Core Runtime Flows

### 1) `POST /api/chat` (sync request/response)

1. Frontend sends `{ session_id, message }`.
2. API route calls `ValidationTeamAgent.chat(session_id, message)`.
3. Agent classifies intent from recent session context.
4. Agent runs iterative tool loop:
   - prompts model with intent-specific system prompt + chat history
   - handles native `tool_calls` or parsed text-form `FN_CALL=True`
   - executes mapped tool and appends tool result back into loop
   - for `data_exploration`, enforces at least one `get_price_summary` call
5. Agent returns:
   - `message`: final narrative text
   - `data`: optional typed artifact captured from tool output
6. Route wraps into `ChatResponse`.

### 2) `WS /api/chat/ws` (streaming)

- Client sends chat messages over WebSocket with `type = "chat"`.
- Agent yields flat events (`StreamEvent`) such as:
  - `intent`
  - `timeline`
  - `tool_start`
  - `tool_end`
  - `text_delta`
  - `artifact`
  - `done`
  - `error`
- Route forwards each event JSON directly to the client.

### 3) `POST /api/run-strategy` (direct execution)

- Skips LLM orchestration and executes a backtest immediately from request params.
- Builds a timeline:
  - receive config
  - run engine
  - complete
- Returns `ChatResponse` with `ArtifactType.BACKTEST`.

### 4) Strategy-plan and backtest tool flow

Used inside the chat/orchestrator path when intent is `strategy_plan` or
`backtest`:

1. `plan_strategy` resolves symbols (explicit list or sector/industry filters).
2. It generates `generate_signals(...)` code via Gemini and validates it in the
   sandbox.
3. It dry-runs that code on sample market data.
4. It returns validated config + generated code for user confirmation.
5. `run_backtest` then executes the engine with that generated code and returns
   the backtest payload.

### 5) Data exploration payload generation flow

1. `get_price_summary` resolves universe (symbols first; else filters).
2. `DataQueryWrapper.get_bars(...)` pulls OHLCV rows from DuckDB views.
3. `compute_exploration_payload(...)` builds chart/stat sections:
   - `metrics`
   - `priceTrend`
   - `returnsDistribution`
   - `volatilitySeries`
   - `topMovers`
4. Agent captures that payload as `ArtifactData`.
5. Agent sends compact context (`compact_exploration_context`) to the model for
   narrative generation.

## Artifact and Narrative Ownership

- Tool output is the canonical source for structured artifact payloads.
- For `data_exploration`, `get_price_summary` output is converted to
  `ArtifactData(type="data_exploration", payload=...)`.
- For `strategy_plan`, `plan_strategy` output is captured as
  `ArtifactData(type="strategy_plan", payload=...)`.
- For `backtest`, `run_backtest` output is captured as
  `ArtifactData(type="backtest", payload=...)`.
- The model is responsible for narrative text, not final artifact shape.
- Timeline entries are appended by backend orchestration before response.

## Tool Registry and Contracts

The agent tool map is built from `tools.ALL_TOOLS`:

- `get_available_filters()`
  - Returns `{ sectors, industries }`.
- `get_symbols(sector?, industry?, name_search?)`
  - Returns matched symbol list with filter echo and count.
- `get_price_summary(start_date, end_date, symbols?, sector?, industry?, name_search?)`
  - Returns structured data exploration payload JSON.
  - Requires either explicit `symbols` or at least one filter.
- `plan_strategy(entry_rule, exit_rule, start_date, end_date, symbols?, sector?, industry?, max_positions?, fill_timing?, trading_fee_pct?)`
  - Returns validated strategy config and generated signal code.
- `run_backtest(entry_rule, exit_rule, generated_code, start_date, end_date, symbols, max_positions?, fill_timing?, trading_fee_pct?)`
  - Returns full backtest payload JSON.

The orchestrator supports both:

- OpenAI-style structured `tool_calls`
- Legacy text style:
  - `FN_CALL=True`
  - `<tool_name>(...)`

## Data Layer Notes

- Data source bootstrap happens in `DataQueryWrapper._bootstrap()`:
  - creates DuckDB temp view `prices` from partitioned Parquet
  - creates DuckDB temp view `symbols_metadata` from CSV
- Query-time constraints:
  - bars are filtered by date range and year partition range
  - selectable fields are allowlisted (`ALLOWED_BAR_FIELDS`)
- Symbol search behavior:
  - filters are AND-combined
  - `industry` and `name_search` use fuzzy matching (`ILIKE`)

## Backtest Engine Notes

- Initial capital is fixed at `100_000`.
- Simulation order per day:
  1. process SELL signals
  2. process BUY signals (respecting `max_positions`)
  3. record mark-to-market equity
- Fill timing options:
  - `next_day_open`
  - `same_day_close`
- Position sizing:
  - currently `equal_weight` is implemented
  - `inverse_volatility` is defined but not yet implemented
- Remaining open positions are force-closed on the final date.

## API Contract (Current)

### `GET /api/health`

- Response:
  - `{ "status": "ok" }`

### `POST /api/chat`

- Request (`ChatRequest`):
  - `session_id: string`
  - `message: string`
- Response (`ChatResponse`):
  - `session_id: string`
  - `message: string`
  - `data: ArtifactData | null`
    - `type: data_exploration | strategy_plan | backtest | diagnostics | comparison | advisor | general | post_backtest_analysis`
    - `payload: object`

### `POST /api/run-strategy`

- Request (`RunStrategyRequest`):
  - `session_id: string`
  - `entry_rule: string`
  - `exit_rule: string`
  - `generated_code: string`
  - `start_date: string` (`YYYY-MM-DD`)
  - `end_date: string` (`YYYY-MM-DD`)
  - `symbols: string[]`
  - `max_positions?: int` (default `10`)
  - `fill_timing?: string` (default `next_day_open`)
  - `trading_fee_pct?: float` (default `0.001`)
- Response:
  - `ChatResponse` with `data.type = "backtest"`

### `WS /api/chat/ws`

- Inbound message shape:
  - `{ "type": "chat", "session_id": string, "message": string }`
- Outbound message shape:
  - `{ "type": StreamEventType, "payload": string }`

## Environment Variables

Loaded from project root `.env` via `alpha_agents/config.py`.

- `GEMINI_API_KEY` (required)
- `GEMINI_BASE_URL` (default: `https://generativelanguage.googleapis.com/v1beta/openai/`)
- `GEMINI_MODEL` (default: `gemini-3.6-flash`)
- `GEMINI_TIMEOUT` (default: `60`)
Market-data paths are project-relative constants in `alpha_agents/config.py`:

- `data/clean/year=*/month=*/*.parquet`
- `metadata/symbols.csv`

## Running Locally

From repository root:

```bash
make backend
```

Backend default URL:

- `http://localhost:8000`

Quick checks:

```bash
curl http://localhost:8000/api/health
```

## Tests

Backend tests are under `alpha_agents/tests/`:

- `test_schemas.py`
- `test_orchestrator.py`
- `test_data_tools.py`
- `test_data_query.py`

Run tests from repository root with `uv`:

```bash
uv run pytest alpha_agents/tests/test_orchestrator.py -q
uv run pytest alpha_agents/tests -q
```

Important:

- Use `uv run pytest ...` (not bare `pytest`) so tests run in the project-managed environment.
