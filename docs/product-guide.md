# Alpha Agents Product Guide

Alpha Agents is a chat-driven research workspace for testing and explaining equity
ideas against the market data packaged with this repository. It turns a
plain-language request into one or more structured research artifacts instead
of treating the chat response itself as the result.

The product has two jobs:

1. Help a user move from a question or trading idea to a concrete, inspectable
   analysis.
2. Keep calculation and presentation separate: tools and the backtest engine
   produce numbers; the model explains what those numbers mean.

It is a research and prototyping tool, not a brokerage, portfolio-management,
or live-trading system.

## The Core Product Model

Every conversation happens in a research session. A session accumulates a
small working context—recent chat, the latest strategy plan, backtest results,
and, after a run, an analysis store. The UI represents the useful outputs as
artifacts that can be selected in the workspace.

```text
User question
    ↓
Intent routing and controlled tools
    ↓
Structured artifact + explanatory response
    ↓
Artifact stays available in the active research workspace
```

There are four primary artifact-producing workflows:

| Workflow               | User starts with                                    | Main output                       | What it enables next                             |
| ---------------------- | --------------------------------------------------- | --------------------------------- | ------------------------------------------------ |
| Data exploration       | A company, symbols, or a sector/industry and period | Market-summary artifact           | Further questions about the selected market data |
| Strategy planning      | Entry/exit rules plus a universe and period         | Validated strategy-plan artifact  | A deterministic backtest                         |
| Backtesting            | A strategy plan                                     | Backtest artifact                 | Post-backtest analysis                           |
| Post-backtest analysis | A question about a completed run                    | Analysis notebook/report artifact | Evidence-led interpretation of the run           |

## What a User Sees

### Home state

The initial page is a focused prompt surface. It includes examples for two
starting points:

- **Data Explorer**: single-stock, sector, and performance/risk questions.
- **Strategy Backtest**: moving-average, mean-reversion, and breakout ideas.

Selecting an example puts a real natural-language request into the same prompt
flow as a user-typed question; examples are shortcuts, not separate features.

### Research workspace

After the first submitted prompt, the application switches to a three-panel
workspace:

- **Artifact sidebar:** the outputs made in this browser session, including
  data, strategy, backtest, notebook, and in-progress artifacts.
- **Result workspace:** renders the selected result or progress while a request
  is streaming.
- **Chat panel:** submits follow-up questions in the context of the same active
  session.

The application shows live intent, tool, timeline, text, artifact, and error
events while an agent request is running. Post-backtest analysis additionally
shows its named pipeline stages and analysis-tool progress.

## The Main User Journeys

### 1. Explore a market question

A user can ask, for example, “Show semiconductor stocks from 2020 through
2024,” or request a specific set of tickers and date range.

Behind the scenes, Alpha Agents resolves the requested universe from explicit
symbols or from sector, industry, or name filters. It reads daily OHLCV data
from the local market-data store and produces a data-exploration artifact with:

- headline metrics;
- a price-trend series;
- a returns distribution;
- a volatility series; and
- ranked top movers.

The agent is required to obtain this structured price summary before it writes
the final exploration narrative. This means charts and metrics come from the
data tool, rather than from model-generated numbers.

### 2. Turn a trading idea into a reviewable plan

A strategy request needs two rules—when to enter and when to exit—along with a
date range and a stock universe. The universe may be a ticker list or a sector
or industry filter. The user can also set maximum simultaneous positions, fill
timing, and a trading-fee percentage.

Alpha Agents asks the model to express the rules as a `generate_signals` function,
then validates that code and dry-runs it against a small real-data sample. A
successful plan artifact includes the resolved universe, original rules,
settings, generated signal code, and a validation preview.

This planning step is intentionally separate from simulation. If a backtest is
requested before the session has a strategy plan, the agent redirects the turn
to strategy planning instead of inventing an unreviewed configuration.

### 3. Run the strategy

The user can run the validated plan from the workspace or request the run in
chat. The backtest engine consumes the plan and local price data, then creates a
backtest artifact containing:

- the strategy configuration and its resolved universe;
- summary performance metrics;
- equity and drawdown series; and
- executed trades.

The simulation is deterministic for a given configuration and data set. It
processes signals day by day, applies the selected fill timing and fee, enforces
the position limit, and closes remaining positions at the end of the test
period. The generated strategy code supplies signals; it does not calculate the
reported portfolio performance itself.

### 4. Ask why a backtest behaved as it did

Once a backtest finishes, Alpha Agents seeds an in-memory analysis store and runs
its deterministic core analyses. A follow-up such as “What drove the drawdown?”
or “How sensitive is this to fees?” can invoke the post-backtest pipeline.

That pipeline works over the stored backtest result and analysis outputs. It
collects additional evidence through controlled analysis tools, assembles a
notebook of metrics/tables/charts/text, and returns a narrative with a
post-backtest analysis artifact. If analysis is requested before a backtest,
the agent redirects to the missing prerequisite: a backtest when a plan exists,
or strategy planning when it does not.

## What Is Deterministic and What Is Model-Assisted

| Concern                                                      | Owner              | Why it matters                                      |
| ------------------------------------------------------------ | ------------------ | --------------------------------------------------- |
| Intent interpretation, explanation, and signal-code drafting | Gemini model       | Lets users work in natural language                 |
| Universe resolution and market summaries                     | Data tools         | Ensures charts and metrics derive from local data   |
| Strategy-code validation and dry run                         | Backtest sandbox   | Rejects unsuitable code before simulation           |
| Trade simulation, fees, equity, drawdown, and metrics        | Backtest engine    | Keeps numeric results reproducible from inputs/data |
| Core post-backtest calculations                              | Analysis executors | Produces evidence before narrative reporting        |

This division is central to the product: the model can suggest and explain, but
the application owns structured outputs and numerical calculations.

## Important Current Boundaries

- **Local data only:** requests use the repository’s Parquet price data and
  symbol metadata. The product does not fetch a live quote during a request.
- **No order execution:** a backtest creates simulated trades only; it cannot
  place orders or access a brokerage account.
- **Session-local state:** backend session and analysis state live in process
  memory. Restarting the backend clears them; they are not a durable research
  archive or collaboration system.
- **No account boundary:** the current code has no authentication, authorization,
  or multi-tenant isolation. Session IDs must not be treated as secure user IDs.
- **Bounded implementation:** available artifacts and workflows are those
  created by the current backend. The frontend can render some additional
  artifact types, but a renderer is not evidence that a full backend workflow
  exists for it.
- **Research can now start without a user:** the
  [Event Detector](design/event-detector.md) in `agent_runtime/` watches for
  large price moves, volume spikes, earnings releases, and SEC filings, and can
  start a full research campaign from one with no prompt. It is separate from
  the workspace described on this page, and both its detection and its
  campaign-starting switches are **off by default**. When the second is on, the
  system consumes model and market-data quota on its own schedule, capped by a
  per-day and per-symbol campaign budget.

## Where to Go Deeper

- [Architecture](backend/architecture.md) explains how requests and state move
  through the system.
- [API](backend/api.md) documents HTTP, WebSocket, artifacts, and events.
- [Agent](backend/agent.md) details session context, intent routing, and tool
  behavior.
- [Data](backend/data.md), [Backtesting](backend/backtesting.md), and
  [Analysis](backend/analysis.md) define the computation behind each workflow.
