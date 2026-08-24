# Data Step Summary (Completed)

We completed the full data pipeline in `docs/data_step.md` (Steps 1-6).

## What We Finished

- **Step 1 - Universe build:** Created `metadata/symbols.csv` (503 symbols + sector/industry metadata).
- **Step 2 - Ingest:** Downloaded yfinance daily OHLCV/Adj Close into `data/raw/*.parquet` (501 symbols succeeded, 2 empty).
- **Step 3 - Clean/normalize:** Standardized schema and types into `data/clean/normalized_prices.parquet`.
- **Step 4 - Partitioned storage:** Wrote Hive-style Parquet partitions to `data/clean/year=YYYY/month=MM/`.
- **Step 5 - Query layer:** Added `scripts/query_duckdb.py` with `get_symbols_by_sector()` and `get_bars()`.
- **Step 6 - Validation smoke test:** Added `scripts/smoke_test.py`; latest run passed and wrote `data/clean/smoke_test_report.json`.

## Final Data Assets

- `metadata/symbols.csv`
- `data/raw/*.parquet`
- `data/clean/normalized_prices.parquet`
- `data/clean/year=YYYY/month=MM/*.parquet`
- `data/clean/clean_summary.json`
- `data/clean/smoke_test_report.json`

## How To Use The Query Layer

### CLI examples

```bash
# Get all symbols in a sector
python3 scripts/query_duckdb.py symbols-by-sector --sector "Information Technology"

# Get bars for specific symbols
python3 scripts/query_duckdb.py bars --symbols AAPL,MSFT --start-date 2020-01-01 --end-date 2020-01-10 --limit 10

# Get bars for a whole sector
python3 scripts/query_duckdb.py bars --sector "Information Technology" --start-date 2010-01-01 --end-date 2015-12-31 --fields symbol,date,adj_close --limit 10
```

### Python usage

```python
from scripts.query_duckdb import DuckDBPriceQuery

q = DuckDBPriceQuery()
tech_symbols = q.get_symbols_by_sector("Information Technology")
bars = q.get_bars(
    symbols=tech_symbols[:10],
    start_date="2015-01-01",
    end_date="2015-12-31",
    fields=["symbol", "date", "adj_close"],
)
print(bars.head())
```
