# Validation Team Technical Documentation

This directory is the implementation reference for `validation_team/`. It is written
from the code and tests in this repository. When a page conflicts with code,
schemas, or tests, the executable implementation wins.

## Map

- [Architecture](architecture.md) — components, boundaries, and runtime flow.
- [API](api.md) — HTTP/WebSocket contracts and streamed events.
- [Agent](agent.md) — sessions, intent routing, tool calls, artifacts.
- [Data](data.md) — Parquet/DuckDB query layer and exploration output.
- [Backtesting](backtesting.md) — strategy lifecycle, code safety, engine.
- [Analysis](analysis.md) — post-backtest store, pipeline, notebook, reports.
- [Tools](tools.md) — callable data, backtest, and analysis tool contracts.
- [Operations](operations.md) — configuration, local development, testing.

## Maintenance Convention

The implementation owner updates the affected page in the same change when a
public API, artifact payload, persistent state, execution boundary, or safety
constraint changes. Tests are the final check for behavioral claims.
