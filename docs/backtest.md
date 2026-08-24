# Backtest System Spec (LLM-Friendly)

## Objective

Add backtesting to the existing chat architecture without changing the API entrypoint.

- Keep `POST /api/chat` as the only user entrypoint.
- Route backtest requests through the current classifier + agent tool loop.
- Keep computation deterministic and tool-owned.
- Keep the LLM focused on orchestration and narrative, not numeric computation.

## Core Design Rules

1. **Single entrypoint**
   - All backtest actions flow through `POST /api/chat`.
2. **Deterministic tools**
   - Backtest math runs in Python tools/engine only.
   - No LLM-generated numbers in final payloads.
3. **Artifact ownership**
   - `run_backtest` owns `BacktestPayload`.
   - `analyze_results` owns `DiagnosticsPayload`.
   - LLM returns narrative text only.
4. **Schema-first**
   - Backend payload fields must match frontend contracts exactly.
5. **Session memory**
   - Store `last_strategy_config` and `last_backtest_run_id` per session.

## Required Backend Additions

### New tools

Create and register:

- `alpha_agents/tools/run_backtest.py`
- `alpha_agents/tools/analyze_results.py`

Register both in `ALL_TOOLS` so the orchestrator can call them.

### Engine module

Create deterministic engine layer used by tools:

- strategy validation
- restricted strategy execution
- day-by-day portfolio simulation
- metric computation

### Orchestrator capture

Generalize artifact capture logic (currently specialized for `get_price_summary`) to:

- capture `run_backtest` output as `backtest` artifact
- capture `analyze_results` output as `diagnostics` artifact

## Conversation Flow (Backtest Intent)

1. Parse strategy request into structured fields.
2. Ask targeted clarification questions for missing required fields.
3. Build/confirm `StrategyConfig`.
4. Run tool once configuration is complete.
5. Return `ChatResponse { message, data }`.

### Expected behavior

- If required fields are missing, ask only for missing fields.
- If diagnostics is requested with no prior run, either:
  - request a run first, or
  - default to `last_backtest_run_id` if available.

## Strategy Generation Approach

K2 Think generates only a Python signal function. The engine validates and executes it in a restricted environment.

Flow:

1. User gives natural-language rules.
2. LLM calls `plan_strategy`.
3. `plan_strategy`:
   - resolves universe (symbols or filters)
   - generates strategy code through K2 prompt
   - validates AST safety
   - dry-runs on a small slice
   - returns `StrategyConfig + generated_code + explanation`
4. LLM shows config summary and asks for confirmation.
5. On confirmation, LLM calls `run_backtest`.
6. Tool returns canonical payload for frontend.

## Supported Strategy Families (Initial)

### 1) Trend Following (MA crossover)

- Entry: `SMA(fast) > SMA(slow)` and price above fast MA
- Exit: inverse crossover or stop loss
- Params: `fastMA`, `slowMA`, `stopLossPct`, `maxPositions`

### 2) 52-week Breakout (momentum)

- Entry: close breaks above rolling 252-day high
- Exit: take profit, stop loss, or max hold period
- Params: `lookbackDays`, `takeProfitPct`, `stopLossPct`, `maxHoldDays`, `positionSizePct`

### 3) Mean Reversion (RSI pullback + regime)

- Entry: low RSI in uptrend regime
- Exit: RSI recovery or max hold period
- Params: `rsiPeriod`, `entryRsi`, `exitRsi`, `trendFilterMA`, `maxHoldDays`

## Data Models (Canonical)

Use these structures as source of truth for tool payloads.

```python
class StrategyConfig(BaseModel):
    universe: list[str]          # resolved ticker symbols
    start_date: str              # YYYY-MM-DD
    end_date: str                # YYYY-MM-DD
    entry_rule: str              # natural-language entry rule
    exit_rule: str               # natural-language exit rule
    position_sizing: str         # fixed: "equal_weight"
    max_positions: int           # default: 10
    fill_timing: str             # fixed: "next_day_open"
    trading_fee_pct: float       # default: 0.001 (10 bps)
    generated_code: str          # generated generate_signals() function

class Trade(BaseModel):
    symbol: str
    side: Literal["long", "short"]
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    pnl_pct: float
    holding_days: int

class BacktestResult(BaseModel):
    config: StrategyConfig
    equity_curve: list[dict]     # [{label, value}]
    drawdown_series: list[dict]  # [{label, value}]
    trades: list[Trade]
    metrics: dict[str, float]
```

### Constraints to enforce

- Long and short positions supported.
- `BUY` opens a long position (only if symbol not already held).
- `SELL` closes an open long position.
- `SHORT` opens a short position (only if symbol not already held).
- `COVER` closes an open short position.
- One position per symbol at a time (long or short, not both).
- Fill timing is only `next_day_open`.
- Position sizing is only `equal_weight`.

## Strategy Code Prompt Contract

Use a planner prompt with these requirements:

- Return only a Python function.
- Function signature:
  - `def generate_signals(data: pd.DataFrame) -> pd.Series:`
- Input columns:
  - `date, open, high, low, close, adj_close, volume`
- Output:
  - `pd.Series` with values in `{"BUY", "SELL", "SHORT", "COVER", "HOLD"}`
- Rules:
  - only `pandas` and `numpy`
  - no side effects / no input mutation
  - handle warmup `NaN` as `HOLD`
  - output length exactly equals input length

## Engine Architecture

### Layer 1: Code validation

`validate_code(code) -> list[str]`

Checks:

- parse with `ast.parse()`
- reject `Import`/`ImportFrom`
- reject dangerous calls (`exec`, `eval`, `open`, `compile`, `__import__`)
- reject dangerous module access (`os`, `sys`, `subprocess`, `shutil`, `pathlib`)
- require function `generate_signals(data)` with one parameter

If invalid, return errors for regeneration.

### Layer 2: Restricted execution

`execute_signal_function(code, data) -> pd.Series`

Checks:

- execute in restricted namespace
- call `generate_signals(data)`
- validate return type is `pd.Series`
- validate length matches input
- validate signal values are only `BUY`, `SELL`, `SHORT`, `COVER`, `HOLD`

## Backtest Simulation Contract

`BacktestEngine.run(config: StrategyConfig) -> BacktestResult`

High-level algorithm:

1. Load bars from `DataQueryWrapper.get_bars(...)`.
2. Run `generate_signals` per symbol.
3. Simulate portfolio day-by-day:
   - start cash: `100000`
   - enforce `max_positions`
   - equal-weight entries
   - apply fee on entry and exit
4. Track daily portfolio value.
5. Close remaining positions on final day.
6. Produce:
   - `equity_curve`
   - `drawdown_series`
   - `trades`
   - `metrics`

Minimum metrics:

- total return
- CAGR
- max drawdown
- Sharpe ratio
- Sortino ratio
- Calmar ratio
- win rate
- profit factor
- average win / average loss
- trade count
- average holding period

## Testing Requirements

Must include:

1. Engine determinism tests.
2. Strategy validation/sandbox tests.
3. Tool payload contract tests.
4. Orchestrator artifact capture tests.
5. Diagnostics-without-prior-run behavior tests.

## Implementation Checklist

- [ ] Add `run_backtest` and `analyze_results` tools.
- [ ] Register tools in `ALL_TOOLS`.
- [ ] Add deterministic backtest engine module.
- [ ] Generalize orchestrator artifact capture for backtest + diagnostics.
- [ ] Add session memory for last config/run.
- [ ] Align payload fields with frontend contracts.
- [ ] Add required tests and pass test suite.
