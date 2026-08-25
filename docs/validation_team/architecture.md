# Validation Team Backend Architecture

This is an **as-built** description of the Python backend under
[`alpha_agents/`](../../alpha_agents/). It documents behavior verified from the current
code, rather than proposed product behavior.

## System at a Glance

Validation Team turns chat requests and structured strategy requests into one of four
artifact types:

- `data_exploration`
- `strategy_plan`
- `backtest`
- `post_backtest_analysis`

The FastAPI service is the backend boundary. It uses Gemini through the
OpenAI-compatible LangChain client for intent classification, tool selection,
strategy-code generation, and follow-up analysis. Historical-market data and
backtest calculations remain local and deterministic once the strategy code
has been chosen.

```mermaid
flowchart LR
    Client[Frontend or API client]
    API[FastAPI\nalpha_agents.api.app]
    Agent[ValidationTeamAgent\nintent + tool loop]
    LLM[Gemini API\nvia ChatOpenAI]
    Tools[LangChain tools]
    Data[DataQueryWrapper\nDuckDB in memory]
    Files[(Parquet prices +\nsymbol metadata CSV)]
    BT[BacktestEngine\nstrategy sandbox]
    Store[AnalysisStore\nper-session, in memory]
    Analysis[Core executors +\nanalysis pipeline]

    Client --> API
    API --> Agent
    Agent <--> LLM
    Agent --> Tools
    Tools --> Data
    Tools --> BT
    Data --> Files
    BT --> Data
    BT --> Store
    Store --> Analysis
    Analysis --> Store
    Agent --> Analysis
```

## Components and Responsibilities

| Area                   | Primary code                                     | Responsibility                                                                                                                    |
| ---------------------- | ------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------- |
| API                    | `api/app.py`, `api/routes/`, `api/schemas.py`    | Defines REST/WebSocket endpoints, CORS, and typed request/response/event envelopes.                                               |
| Dependency lifetime    | `api/deps.py`                                    | Instantiates one process-wide `ValidationTeamAgent`; it owns the session dictionary.                                                     |
| Conversation agent     | `agent/orchestrator.py`                          | Classifies intent, selects prompts, runs a bounded tool loop, captures artifacts, and records timeline entries.                   |
| Session state          | `agent/session.py`, `agent/models.py`            | Holds chat history, history summary cursor, recent artifacts, last strategy config, and optional analysis store.                  |
| General tools          | `tools/data_tools.py`, `tools/backtest_tools.py` | Exposes data discovery, exploration, plan generation, and backtest execution to the conversation agent.                           |
| Market data            | `data/query.py`                                  | Creates DuckDB temporary views over Parquet and CSV sources; queries bars/universes and builds exploration payloads.              |
| Strategy execution     | `backtest/`                                      | Generates and validates `generate_signals`, simulates a portfolio, and serializes results for the frontend.                       |
| Post-backtest analysis | `analysis/`                                      | Stores named data objects, runs deterministic diagnostics, then optionally runs staged LLM-assisted analysis and report assembly. |
| Sandboxing             | `sandbox.py`, `backtest/sandbox.py`              | Applies AST validation and restricted namespaces to generated strategy and analysis code.                                         |

## API Entry Points

All routes are prefixed with `/api`:

| Endpoint             | Execution path                                                                                                                            |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /chat`         | Synchronous `ValidationTeamAgent.chat(session_id, message)`.                                                                                     |
| `WS /chat/ws`        | Streaming `ValidationTeamAgent.chat_stream(session_id, message)`; forwards intent, timeline, tool, text, artifact, completion, and error events. |
| `POST /run-strategy` | Direct deterministic backtest path; bypasses intent classification and the conversation tool loop.                                        |
| `POST /run-analysis` | Direct staged post-backtest analysis; requires an `AnalysisStore` already attached to the requested session.                              |
| `GET /health`        | Liveness response.                                                                                                                        |

## Chat Request Flow

The chat route has a sync and a streaming implementation with the same broad
logic. The agent accepts both native OpenAI-style `tool_calls` and the model's
text-form `FN_CALL=True` convention.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API route
    participant Q as ValidationTeamAgent
    participant S as Session
    participant L as Gemini
    participant T as Tool

    C->>A: chat(session_id, message)
    A->>Q: chat or chat_stream
    Q->>S: load/create session; summarize old history
    Q->>L: classify intent using recent context
    L-->>Q: artifact intent
    Q->>Q: redirect if strategy/backtest prerequisite is absent
    loop up to MAX_TOOL_ITERATIONS
        Q->>L: system prompt + history + tool schemas
        alt structured tool call or FN_CALL
            L-->>Q: function name and arguments
            Q->>S: apply prior strategy defaults
            Q->>T: execute
            T-->>Q: JSON result
            Q->>Q: capture artifact and compact LLM context
        else final narrative
            L-->>Q: final text
        end
    end
    Q->>S: save user/assistant turns and artifact
    Q-->>A: ChatResult or StreamEvents
    A-->>C: ChatResponse or WebSocket events
```

For `data_exploration`, the orchestrator will not accept a final narrative
until `get_price_summary` has supplied the structured exploration artifact.
For `strategy_plan`, `plan_strategy` is the artifact-owning tool. For
`backtest`, `run_backtest` is the artifact-owning tool and triggers core
post-backtest diagnostics.

## Data and Backtest Flow

`DataQueryWrapper` opens an in-memory DuckDB connection per wrapper instance.
It defines temporary `prices` and `symbols_metadata` views over configured
local files. It is not a persistent application database.

```mermaid
flowchart TD
    Request[Tool args or RunStrategyRequest]
    Query[DataQueryWrapper]
    DuckDB[(DuckDB temporary views)]
    PriceFiles[(data/clean/year=*/month=*/*.parquet)]
    Symbols[(metadata/symbols.csv)]
    Plan[plan_strategy]
    Codegen[LLM code generation]
    Validate[AST validation + dry run]
    Engine[BacktestEngine]
    Signals[Per-symbol generate_signals]
    Result[BacktestResult]
    Payload[Frontend backtest payload]

    Request --> Query --> DuckDB
    PriceFiles --> DuckDB
    Symbols --> DuckDB
    Request --> Plan --> Codegen --> Validate
    Query --> Engine
    Validate --> Engine
    Engine --> Signals --> Result --> Payload
```

The engine loads OHLCV bars, executes the validated signal function per symbol,
then simulates position opening/closing by date. It supports long and short
signals, fill timing, transaction fees, maximum positions, position sizing,
equity/drawdown series, and summary metrics. The output mapper in
`backtest/results.py` converts the typed result to the frontend artifact shape.

## Post-Backtest Analysis Flow

After a successful backtest, the runtime seeds an `AnalysisStore` with
backtest-derived tables and metrics. The core executor pipeline runs four
deterministic diagnostics: performance attribution, drawdown analysis,
transaction-cost sensitivity, and robustness checks. Failures in this automatic
step are logged but do not fail the completed backtest response.

```mermaid
flowchart LR
    B[BacktestResult]
    Seed[AnalysisStore.seed_from_backtest]
    Core[run_core_analysis_pipeline]
    Artifacts[AnalysisArtifact records\ntables, metrics, charts]
    User[Post-backtest question]
    Pipeline[AnalysisPipelineOrchestrator]
    Notebook[NotebookManager]
    Report[analysis_notebook payload]

    B --> Seed --> Core --> Artifacts
    User --> Pipeline
    Artifacts --> Pipeline
    Pipeline -->|data; outline; conflicts; narrative; charts; compile| Notebook
    Notebook --> Report
```

The LLM-driven analysis pipeline can request additional data/analysis code
through tools that are bound to the session's `AnalysisStore`. It executes the
stages in order and permits one rewind from narrative to data when the narrative
identifies missing information. Report blocks and chart references are compiled
into the `post_backtest_analysis` artifact payload.

## State, Ownership, and Lifetime

| State                                    | Owner                                 | Lifetime / implication                                                                                                       |
| ---------------------------------------- | ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Chat sessions                            | `ValidationTeamAgent._sessions`              | In-process only; lost on service restart and not shared across workers.                                                      |
| Current agent session                    | `ValidationTeamAgent._current_session`       | Mutable instance field used during tool-triggered post-backtest setup; assumes one agent instance's current request context. |
| Chat history and artifacts               | `Session`                             | Per `session_id`, in memory; history is summarized after a threshold.                                                        |
| Analysis tables/charts/metrics/artifacts | `AnalysisStore` in `SessionState`     | Per session, in memory; no database or cross-session visibility.                                                             |
| DuckDB views                             | `DataQueryWrapper`                    | Per wrapper, in-memory connection over local files.                                                                          |
| Price and symbol data                    | `data/clean/`, `metadata/symbols.csv` | Local filesystem data source, configured by `alpha_agents/config.py`.                                                            |

## Source-of-Truth Boundary

The code in `alpha_agents/` is authoritative for runtime behavior and contracts.
Endpoint registration, Pydantic schemas, tool signatures, and tests take
precedence if this document falls out of date. Update the relevant page in this
directory with every change to a public API, artifact payload, execution
boundary, or safety constraint.

## Related Implementation Files

- [`alpha_agents/api/app.py`](../../alpha_agents/api/app.py): application/router setup.
- [`alpha_agents/agent/orchestrator.py`](../../alpha_agents/agent/orchestrator.py): chat,
  streaming, intent redirects, tool loop, and post-backtest handoff.
- [`alpha_agents/data/query.py`](../../alpha_agents/data/query.py): data access and
  exploration payload generation.
- [`alpha_agents/backtest/engine.py`](../../alpha_agents/backtest/engine.py): portfolio
  simulator.
- [`alpha_agents/analysis/store.py`](../../alpha_agents/analysis/store.py): analysis data
  bus.
- [`alpha_agents/analysis/pipeline.py`](../../alpha_agents/analysis/pipeline.py): staged
  report-analysis orchestration.
