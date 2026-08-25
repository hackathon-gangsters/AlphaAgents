# Tool contracts

Validation Team exposes LangChain tools for data exploration and strategy execution. Analysis tools are constructed per analysis session and are not global agent tools.

## Data exploration

| Tool                    | Inputs                                         | Result                                                                                  |
| ----------------------- | ---------------------------------------------- | --------------------------------------------------------------------------------------- |
| `get_available_filters` | none                                           | JSON lists of sectors and industries.                                                   |
| `get_symbols`           | one or more of sector, industry, name search   | JSON filter echo, count, and matching symbols.                                          |
| `get_price_summary`     | date range plus symbols or a metadata selector | JSON exploration payload: metrics, monthly trend, return histogram, volatility, movers. |

Explicit symbols take precedence over selectors in `get_price_summary`; the tool errors if it cannot resolve a universe.

## Strategy and execution

| Tool            | Inputs                                                                             | Result                                                                                    |
| --------------- | ---------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `plan_strategy` | entry/exit rules, dates, explicit symbols or sector/industry, execution parameters | Resolves universe, generates and dry-runs signal code, returns validated config and code. |
| `run_backtest`  | dates, symbols, generated code, optional rules/execution parameters                | JSON frontend payload with metrics, curves, trades, config, and explanation.              |

`plan_strategy` accepts sector/industry but not name search. It calls the configured remote Gemini-compatible model and therefore requires its API configuration. `run_backtest` does not call the model; it still requires valid signal code. `fill_timing` must map to `next_day_open` or `same_day_close`.

## Session-bound analysis tools

`build_analysis_tools(store)` returns three tools closing over one `AnalysisStore`:

- `get_schema()` returns table column types, counts, three-row previews, metric values, chart summaries, and artifact IDs.
- `execute_python_code(code, input_refs, output_name=None)` validates and executes pandas/NumPy code with requested store tables injected by name. Code must assign `result`. DataFrames, Series, arrays/lists, dicts, and scalars are captured into store tables or metrics and summarized as JSON.
- `plot(data_ref, chart_type, x_key, y_key, title, chart_name=None)` stores a frontend chart spec. Supported chart types are line, area, bar, histogram, scatter, heatmap, candlestick, boxplot, waterfall, and treemap.

Analysis execution shares the application's AST/restricted-namespace guardrails. It is not a security boundary suitable for executing hostile tenant code. The tools also retain all computed data in memory for the session.

## Known limits / TODO

- Tool output is JSON strings rather than typed transport objects; callers must handle validation/error payloads.
- No per-tool pagination, cost budgeting, or large-result limits beyond previewing returned tool summaries.
- `execute_python_code` only injects tables, not named metrics or charts.
- `plot` checks column names and chart type but does not validate whether a selected chart type semantically fits the data.
