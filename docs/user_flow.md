# User Flow Specification (LLM-Friendly)

## Purpose
Define deterministic user flows for the quant copilot UI.

Primary functions:
- explore data
- create and run strategy backtests
- diagnose and improve strategies

All successful flows generate at least one research artifact.

## Actors and Systems
- `user`: provides intent, confirms run decisions
- `ai_agent`: parses intent, asks clarifying questions, explains outputs
- `execution_system`: data query + backtest + analysis tools
- `ui_shell`: sidebar + center workspace + right panel

## Shared Preconditions
- User is inside one active research session.
- UI regions are visible: left sidebar, center workspace, right panel.

## Step 0: Session Start (Common Entry)

### Initial State
- Left sidebar shows session root with zero or more artifacts.
- Center workspace shows blank-state actions:
  - `Explore Data`
  - `Create Strategy`
  - `Open Existing Artifact`
- Right panel shows AI input/chat.

### Exit Conditions
User chooses one of:
- data exploration flow
- strategy backtest flow
- open existing artifact

## Flow 1: Data Exploration

### Trigger
User asks for a market slice, for example:
`Show US tech stocks from 2010 to 2015.`

### Steps
1. **Parse request (`ai_agent`)**
   - Extracts: universe, date range, frequency.
   - Confirms interpretation when needed.

2. **Execute data pull (`execution_system`)**
   - Query price data (OHLCV).
   - Compute summary analytics (returns, volatility, drawdowns, top movers).

3. **Create artifact (`ui_shell`)**
   - Add sidebar item of type `data_exploration`.
   - Example title: `Data - Tech 2010-2015`.

4. **Render results (`ui_shell`)**
   - Center workspace displays:
     - price index trend
     - returns distribution
     - volatility chart
     - top gainers/losers
     - summary statistics

5. **Explain (`ai_agent`)**
   - Provide concise interpretation bullets.

### Completion
A data exploration artifact exists and is open in center workspace.

## Flow 2: Strategy Backtest

### Trigger
User provides strategy intent in natural language.

### Steps
1. **Parse strategy (`ai_agent`)**
   - Extract:
     - universe
     - time range
     - entry rule
     - exit rule
     - position sizing

2. **Fill missing fields (`ai_agent`)**
   - If required fields are missing, ask targeted questions.
   - Typical missing fields:
     - execution timing
     - trading fee assumption
     - max concurrent positions

3. **Show structured strategy (`ai_agent` + `ui_shell`)**
   - Present normalized strategy config for confirmation.
   - User action: `Run Backtest`.

4. **Execute backtest (`execution_system`)**
   - Pull required data.
   - Simulate positions/trades.
   - Compute metrics and time series.

5. **Create artifact (`ui_shell`)**
   - Add artifact of type `backtest`.

6. **Render and explain (`ui_shell` + `ai_agent`)**
   - Center workspace displays:
     - performance summary
     - equity curve
     - drawdown chart
     - trade table
     - strategy rule display
   - Agent provides concise explanation of outcomes and risks.

### Completion
A backtest artifact exists and is open in center workspace.

## Flow 3: Strategy Diagnostics

### Trigger
User requests deeper explanation after a backtest, for example:
`Explain performance`.

### Preconditions
At least one backtest artifact exists.

### Steps
1. **Run diagnostic analyses (`execution_system`)**
   - Performance by period (for example year/regime).
   - Profit concentration by top trades.
   - Sensitivity checks (for example transaction costs).

2. **Create diagnostics artifact (`ui_shell`)**
   - Add artifact of type `diagnostics`.
   - Example title: `Diagnostics - ATH Breakout`.

3. **Render + narrate (`ui_shell` + `ai_agent`)**
   - Center shows diagnostic visuals/tables.
   - Agent summarizes key drivers of performance.

### Completion
A diagnostics artifact exists and is open in center workspace.

## Flow 4: Guided Improvements

### Trigger
User requests controlled experiments, for example:
`Test variations`.

### Preconditions
At least one baseline backtest artifact exists.

### Steps
1. **Propose bounded variants (`ai_agent`)**
   - Suggest small parameter grid (limited count).
   - Example:
     - MA length: 60/90/120
     - stop loss: 40/50/60 percent

2. **User selects variants (`user`)**
   - User confirms which variants to run.

3. **Execute variants (`execution_system`)**
   - Run each variant as separate backtest.

4. **Create child artifacts (`ui_shell`)**
   - One `backtest` artifact per variant.

5. **Create aggregate comparison (`ui_shell`)**
   - Add artifact of type `comparison`.
   - Example title: `Comparison - MA Variants`.

6. **Render + conclude (`ui_shell` + `ai_agent`)**
   - Center shows:
     - side-by-side metric table
     - equity curve overlay
     - drawdown comparison
   - Agent provides recommendation with reasoning.

### Completion
Variant backtests and a comparison artifact exist in sidebar.

## Artifact-Centric Navigation Flow

### Trigger
User clicks any artifact in left sidebar.

### Behavior
- Selected artifact becomes active context.
- Center workspace re-renders for that artifact type.
- Right panel can reference that artifact in follow-up prompts.

### Completion
User can switch context without re-running analysis.

## Global State Transition (High Level)
`user intent -> ai parse/clarify -> structured config -> execute -> artifact create -> center render -> agent explain -> optional iterate`

## Out of Scope
- Reproducible report export flow (JSON/PDF).
- Detailed style/visual design specs.
- Backend implementation details.
