# Data layer

`alpha_agents.data` provides read-only market-data access over partitioned Parquet files and a symbols CSV. It is used by the exploration tools and by the backtest engine.

## Sources and bootstrap

`DataQueryWrapper` opens an in-memory DuckDB connection for each wrapper instance. At construction it requires both configured sources to exist:

- `data/clean/year=*/month=*/*.parquet` (the default `PARQUET_GLOB`)
- `metadata/symbols.csv` (the default `SYMBOLS_CSV`)

It creates temporary `prices` and `symbols_metadata` views. `prices` normalizes `symbol`, `date`, OHLC, `adj_close`, and `volume`, while retaining Hive-partition `year` and `month`. Calls fail early with `FileNotFoundError` when either source is absent.

## Query contract

| Method                                                   | Behavior                                                                                                                                                                                            |
| -------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `get_bars(symbols, start_date, end_date, fields=None)`   | Returns rows ordered by date then symbol. Filters date and partition year; an empty symbol list means all symbols. Field selection is limited to `symbol`, `date`, OHLC, `adj_close`, and `volume`. |
| `search_symbols(...)`                                    | AND-combines optional sector, partial industry, and partial name/ticker filters. With no filter it returns no symbols.                                                                              |
| `get_symbols_by_sector`, `get_sectors`, `get_industries` | Metadata discovery helpers. Sector comparison is case-insensitive; industry search is partial and case-insensitive.                                                                                 |

Query values are parameterized; the configured file paths are escaped before constructing DuckDB view SQL.

## Exploration payload

`compute_exploration_payload(df)` produces the frontend-shaped camelCase payload consumed by `get_price_summary`:

- `metrics`: company count, trading-day count, abbreviated row count, and `adj_close` missingness.
- `priceTrend`: monthly mean adjusted close across the selected symbols.
- `returnsDistribution`: fixed-bin histogram of per-symbol daily adjusted-close returns, clipped to ±10%.
- `volatilitySeries`: monthly standard deviation of all daily returns, annualized with 252 days.
- `topMovers`: up to 10 gainers plus 10 losers based on each symbol's first/last adjusted close.

Empty input returns empty arrays for every field. `compact_exploration_context()` reduces this payload for model context to aggregate metrics, start/end trend, five gainers/losers, and the most recent 12 volatility observations.

## Callers

`tools/data_tools.py` exposes metadata discovery, symbol search, and summary exploration. The backtest engine uses `get_bars` with the configured universe and dates.

## Known limits / TODO

- No persistent connection, caching, or connection lifecycle method; every tool call creates a new DuckDB wrapper.
- Dates are stored/cast as strings and expected to be ISO-sortable. Input date validation is delegated to callers.
- There is no pagination or row limit when querying a large universe.
- The aggregate price trend is an unweighted average of nominal share prices, not an index or return series.
