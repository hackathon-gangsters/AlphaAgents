# Development Order

## Phase 0: Data Foundation

### Goal
Reliably store and retrieve daily stock prices fast.

### Build Components

#### 1. Ingestion Script
- Download/collect daily OHLCV for a limited US universe (e.g., S&P 500)

#### 2. Storage
- Use Parquet files or a simple database table

#### 3. Metadata Table
- Map ticker → sector/industry (enables "tech stocks" queries)

#### 4. Query Function
- Function: `get_prices(universe, start_date, end_date) -> dataframe`
- Returns: row count, number of tickers, missing days summary

### Definition of Done
- **Example Request:** "US tech 2010–2015"
- **Expected Output:** "Pulled 120 tickers, 1.8M rows, missingness <1%"
- **Performance:** Response time fast enough for demo (seconds)

---

## Phase 1: Backtest Engine MVP (Structured Input Only)

### Goal
Create a deterministic backtest runner that works without any LLM.

### Build Components

#### 1. Strategy Settings (JSON Format)
- Universe
- Date range
- Buy rule
- Sell rule
- Position sizing
- Max positions
- Trading costs (fixed % per trade) - *may remove if too complex*
- Fill timing: buy/sell at next day open

#### 2. Core Simulator
- Loops day-by-day
- Tracks cash, positions, portfolio value
- Handles entry/exit, stop loss, take profit

#### 3. Output Metrics
- Total return
- Biggest drop (drawdown)
- Number of trades
- Win rate
- Portfolio value series for charting

### Definition of Done
A hardcoded JSON strategy runs end-to-end and produces the same results every time.

---

## Phase 2: Data Explorer UI/API

### Goal
Show that the system can pull data slices and summarize them.

### Build Components

#### 1. Endpoint/Function
- **Input:** "sector=tech, 2010–2015"
- **Outputs:**
  - Summary stats (average return, volatility, best/worst names)
  - Simple charts (price index, volatility over time)
  - "What I pulled" details:
    - Tickers used
    - Date range
    - Data fields
    - Row counts

### Definition of Done
User can explore datasets without running a strategy.

---

## Phase 3: Natural Language → Strategy Settings

### Goal
User writes strategy in plain English; system converts it to structured settings and runs.

### Build Components

#### 1. Prompt-to-JSON Translator
- Reads user text
- Outputs Strategy Settings JSON + "assumptions I made"

#### 2. Guardrails
- Validate JSON fields exist
- Reject unsafe/ambiguous output (missing universe/date/entry/exit)

#### 3. Execution
- Once JSON passes validation → backtest engine runs → report

### Definition of Done
- **Example Prompt:** "Buy fintech on all-time highs, sell at 2x, stop at half, 2% per trade, 2015–2020"
- **Expected Output:** JSON + assumptions + backtest results

---

## Phase 4: Strategy Planner (Clarifying Questions + Defaults)

### Goal
If user is vague, the system asks 3–6 targeted questions, then runs.

### Build Components

#### 1. Required Fields Checklist
- Universe
- Date range
- Entry rule
- Exit rule
- Position sizing
- Fill timing
- Max positions

#### 2. Question Generator
- Asks only what's missing
- Offers simple defaults (e.g., "If you're not sure, we can use 2010–2020 and S&P 500")

#### 3. Final Step
- Produce completed Strategy Settings JSON → run backtest

### Definition of Done
- **Example Prompt:** "Buy when above moving average"
- **Expected Behavior:** The system asks for missing items, fills defaults, then runs

---

## Phase 5: Diagnostics Report

### Goal
Make the output look intelligent and trustworthy, not just a number dump.

### Build Components

#### 1. Post-Run Analysis
- What years contributed most profit/loss
- Distribution of wins/losses
- Drawdown period highlight (when it hurt most)
- "Sensitivity to costs" (rerun with slightly higher fees)

#### 2. Output Format
- Short bullet insights
- 1–2 charts
- Key metrics

### Definition of Done
Every backtest returns: results + "why it behaved like this"

---

## Phase 6: Guided Improvements (Bounded Experiments)

### Goal
Show iteration without looking like random overfitting.

### Build Components

#### 1. Small Experiment Runner
- Vary 1–2 parameters in a small set (e.g., MA length 60/90/120)
- Cap number of runs (e.g., max 6–12)

#### 2. Simple Evaluation
- Compare return + drawdown side-by-side

#### 3. Optional but Strong
- Split time into "train" and "test" periods so improvements aren't fake

### Definition of Done
System proposes 3–6 variations, runs them, and recommends one with reasoning.
