# Post-backtest analysis

Post-backtest analysis is session-scoped, in-memory enrichment of a completed backtest. It has a deterministic core and an optional LLM-driven report pipeline.

## Data bus and contracts

`AnalysisStore` holds named DataFrames, chart-spec dictionaries, scalar metrics, and `AnalysisArtifact`s. `seed_from_backtest(result, price_data)` creates `equity_curve`, `drawdown_series`, `trades`, and `price_data` tables, then stores all backtest metrics. Artifact IDs are sequential (`a_001`, ...); notebook IDs are sequential (`blk_001`, ...).

The report orchestrator is intentionally given artifact summaries and store schema previews rather than raw artifact data. Tables are still available to its bound analysis tools. Store and notebook data are not persistent across process/session loss.

## Deterministic core

After a backtest, `run_core_analysis_pipeline()` attempts each task independently and stores its artifact; one task failure is logged and does not stop the others.

| Task                         | Outputs                                                 | Important interpretation                                                                       |
| ---------------------------- | ------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| Performance attribution      | PnL by symbol, trade counts, waterfall                  | Sums per-trade percentage PnL; it is not dollar-weighted attribution.                          |
| Drawdown analysis            | Drawdown episodes, underwater chart                     | Episodes are consecutive negative drawdown dates.                                              |
| Transaction-cost sensitivity | Cost table and line chart                               | Applies flat round-trip costs linearly to trade percentage PnL; it is not a re-run simulation. |
| Robustness check             | Equal-length subperiod metrics, optional rolling Sharpe | Tests time stability only; it does not vary strategy parameters.                               |

Artifacts include summary bullets, evidence claims/refs, assumptions, limitations, and provenance. `NotebookManager` is append-only and emits renderable backtest, metric, table, chart, text, and error blocks. Report helpers add base tables and deterministic artifact blocks, resolve refs, and build the `analysis_notebook` payload with an artifact index.

## LLM report pipeline

`AnalysisPipelineOrchestrator` runs these stages: data collection, report outline, conflict detection, narrative, chart generation, and compilation. Data and chart agents use session-bound analysis tools; the report stages use focused prompts. The narrative may identify data gaps and rewind once to data collection. Data and chart tool loops are capped at 6 and 4 iterations respectively; normal agent-loop budgets also apply from analysis constants.

The `/run-analysis` endpoint requires an existing session `analysis_store`, runs this pipeline, adds a system/user-history note plus the narrative, and returns `POST_BACKTEST_ANALYSIS` data. The standard backtest paths seed the store and run the deterministic core before analysis is requested.

## Known limits / TODO

- No durable analysis storage, concurrent-session synchronization, or artifact versioning.
- Conflict detection and narrative quality depend on the configured model and prompt-conformant JSON.
- Data-gap retry is capped at one pass.
- Charts are lightweight frontend specs; no image export or schema validation beyond tool inputs.
- Cost, attribution, and robustness outputs are diagnostic approximations, not independent portfolio re-simulations.
