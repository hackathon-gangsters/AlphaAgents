# Operations and Development

**Status: Current, except where noted.** This is a concise backend operations
reference. The root [README](../../README.md) remains the fuller stack and
deployment guide.

## Configuration

`alpha_agents/config.py` loads the project-root `.env` and supplies:

| Variable          | Purpose                                 | Default                                                    |
| ----------------- | --------------------------------------- | ---------------------------------------------------------- |
| `GEMINI_API_KEY`  | Gemini API credential                   | empty (required for live model use)                        |
| `GEMINI_BASE_URL` | Gemini OpenAI-compatible API base URL   | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| `GEMINI_MODEL`    | Model identifier                        | `gemini-3.6-flash`                                         |
| `GEMINI_TIMEOUT`  | Model request timeout in seconds        | `60`                                                       |
| `CORS_ORIGINS`    | Comma-separated API CORS origins        | localhost Vite/React defaults                              |

The data layer expects project-relative sources configured in code:

- `data/clean/year=*/month=*/*.parquet`
- `metadata/symbols.csv`

## Local Development

Use the root Make targets for normal development:

```bash
make dev       # backend and frontend development setup
make backend   # FastAPI service
make frontend  # Vite frontend
make stack     # Docker-based full stack
```

The FastAPI application is `alpha_agents.api.app:app`. Its health endpoint is
`GET /api/health`.

## Tests

Backend tests live in `alpha_agents/tests/`. Run the focused suite while editing a
subsystem, then the package suite before merging:

```bash
uv run pytest alpha_agents/tests -q
```

Key coverage groups include API routes, WebSocket streaming, agent
orchestration, data queries/tools, strategy/backtest execution, and analysis
store/pipeline/report behavior.

## Operational Constraints

- Chat/session and analysis state are process-local in the current backend;
  restarting the process clears them.
- Market data is read from local Parquet and metadata files, not fetched by a
  request handler.
- Generated strategy code is validated and executed through the backtest
  sandbox. See [Backtesting](backtesting.md).
