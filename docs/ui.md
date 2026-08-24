# UI Specification (LLM-Friendly)

## Purpose
Define the product UI as a structured quantitative research workspace with three persistent regions:
- left: artifact navigation
- center: artifact content
- right: AI copilot interaction

This document is the source of truth for layout behavior and panel responsibilities.

## Core Concepts

### Research Session
A session is a container for all artifacts created from one investigation.

### Research Artifact
An artifact is a saved output of one completed step. Artifacts are selectable and reproducible.

Allowed artifact types:
- `data_exploration`
- `backtest`
- `diagnostics`
- `comparison`

Each artifact should have:
- `id`
- `type`
- `title`
- `created_at`
- `inputs_summary`
- `result_summary`

## Global Layout
The screen has 3 fixed regions:

1. **Left Sidebar (navigation)**
2. **Center Workspace (results)**
3. **Right Panel (AI agent)**

## Left Sidebar: Research Artifacts

### Responsibility
Show ordered history of artifacts in the current session.

### Rules
- Sidebar stores artifact references, not chart objects.
- Each row maps to exactly one artifact.
- Selecting a row loads that artifact in center workspace.
- New artifact appears immediately after a successful run.
- Artifact order defaults to chronological (oldest to newest or newest to oldest, but consistent).

### Example List
- `Data - Tech 2010-2015`
- `Backtest - ATH Breakout`
- `Backtest - MA90`
- `Comparison - ATH vs MA90`

## Center Workspace: Results and Analysis

### Responsibility
Render full analytical output for the selected artifact.

### Rendering by Artifact Type

#### `data_exploration`
- price trend or index chart
- returns distribution
- volatility over time
- top gainers/losers
- dataset summary (tickers, period, rows)

#### `backtest`
- performance summary metrics
- equity curve
- drawdown chart
- trade list/table
- strategy logic (structured rules)

#### `diagnostics`
- performance decomposition (for example: by year or regime)
- concentration analysis (for example: top trades impact)
- sensitivity checks (for example: fees)
- plain-language explanation bullets

#### `comparison`
- side-by-side metric table
- overlaid equity curves
- drawdown comparison
- recommendation summary

## Right Panel: AI Agent

### Responsibility
Handle all user-agent interaction and orchestration.

### Capabilities
- parse natural language requests
- ask clarifying questions when required fields are missing
- present structured strategy assumptions before execution
- trigger data/backtest/diagnostic/comparison actions
- explain results in concise plain language

### Expected Interaction Pattern
`user request -> parse/clarify -> structured config -> execute -> artifact created -> center render`

## Interaction Contracts

### Artifact Selection Contract
- **Trigger:** user clicks artifact in left sidebar.
- **System action:** load artifact payload and render in center workspace.
- **Agent behavior:** right panel may provide optional short context about selected artifact.

### Execution Contract
- **Trigger:** user confirms run.
- **System action:** execute tool chain and create artifact.
- **Completion condition:** artifact is added to sidebar and auto-opened in center workspace.

## Empty State
When no artifact exists yet:
- left sidebar: session root only
- center workspace: guided start options
  - `Explore Data`
  - `Create Strategy`
  - `Open Existing Artifact`
- right panel: AI welcome prompt with examples

## Non-Goals
- This document does not define backend implementation details.
- This document does not define visual styling tokens (color, spacing, typography).
- This document does not define reproducible report export UX.
