# Data Pipeline Implementation

**Objective:** Build a one-time data pipeline to create a fast local "price database" for US stocks

**Approach:** yfinance → cleaned Parquet → DuckDB queries

---

## Goal

Create a performant local data store for backtesting:

- **Data:** Pull daily OHLCV (Open, High, Low, Close, Volume) + Adj Close
- **Universe:** Chosen US stock universe (e.g., S&P 500 or custom CSV list)
- **Time range:** Backfill from 2010-01-01 to fixed end date (2025-12-31 or today)
- **Performance:** Store locally for fast queries by date range + stock group
- **Update frequency:** One-time setup (no daily updates needed)

---

## Tech Stack

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Language | Python | Main development language |
| Data source | yfinance | Download historical price data |
| Storage | Partitioned Parquet | Efficient columnar storage |
| Query engine | DuckDB | Fast SQL queries over Parquet |
| Metadata | CSV/SQLite | Symbol → sector/industry mapping |

---

## Project Structure

```
data/
  raw/              # Optional: raw yfinance outputs per symbol or batches
  clean/            # Partitioned parquet output
scripts/
  build_universe.py
  ingest_yfinance.py
  clean_and_write_parquet.py
  query_duckdb.py
  smoke_test.py
metadata/
  symbols.csv       # Columns: symbol, name, sector, industry
```

---

## Implementation Steps

### Step 1: Build Universe

**Purpose:** Define the stock universe to track

**Input:**
- CSV list of tickers (preferred), OR
- Hardcoded list for demo (e.g., S&P 500 tickers)

**Output:**
- `metadata/symbols.csv` with columns:
  - `symbol` (required)
  - `name` (optional)
  - `sector` (required - even "Unknown" is acceptable)
  - `industry` (optional)

**Note:** Sector column is essential for filtering (e.g., "tech stocks" query)

---

### Step 2: One-time Ingest from yfinance

**Script:** `scripts/ingest_yfinance.py`

**Process:**
For each symbol in `symbols.csv`:

1. Download daily bars from yfinance
   - Start date: 2010-01-01
   - End date: [configurable, e.g., 2025-12-31 or today]
2. Extract columns:
   - Date
   - Open, High, Low, Close
   - Volume
   - Adj Close (if available)
3. Write to `data/raw/{symbol}.parquet` or `data/raw/{symbol}.csv` (optional step)

**Error handling:**
- Add retry logic for failed downloads
- Log all failures
- Continue processing remaining symbols on failure

---

### Step 3: Clean and Normalize

**Script:** `scripts/clean_and_write_parquet.py`

**Process:**

1. Read each raw symbol file
2. Normalize to standard schema:
   - `symbol` (string)
   - `date` (YYYY-MM-DD format)
   - `open`, `high`, `low`, `close`, `adj_close` (float)
   - `volume` (int)
3. Data quality:
   - Drop duplicates
   - Sort by date
   - Ensure type consistency

**Pricing decision:**
- Use `adj_close` for backtests (recommended)
- Keep `close` as well for reference

---

### Step 4: Write Partitioned Parquet Storage

**Purpose:** Create fast-read storage optimized for time-series queries

**Output structure:**
```
data/clean/
  year=2010/
    month=01/
      part-*.parquet
    month=02/
      part-*.parquet
  year=2011/
    month=01/
      part-*.parquet
  ...
```

**Data format:**
- Each row = one (symbol, date) bar with all fields
- Partitioned by year and month for efficient filtering

**Implementation:**
- Use `pyarrow` to write partitioned dataset

---

### Step 5: DuckDB Query Layer

**Script:** `scripts/query_duckdb.py`

**Purpose:** Provide fast query interface over Parquet files

**Setup:**
- Create DuckDB connection (no server required)
- Query Parquet files directly
- Load `metadata/symbols.csv` into DuckDB as table for sector filtering

**Core functions:**

#### Function 1: `get_symbols_by_sector(sector_name) -> list[str]`
- Returns list of symbols matching sector
- Example: "tech stocks" = `sector='Technology'`

#### Function 2: `get_bars(symbols, start_date, end_date, fields=None) -> DataFrame`
- Returns pandas DataFrame with price bars
- Filters by symbols and date range
- Optional field selection

**Example query:**
```sql
SELECT * 
FROM 'data/clean/**/*.parquet' 
WHERE date BETWEEN ? AND ? 
  AND symbol IN (...)
```

**Performance optimization:**
- Filter on partition columns (year/month) when possible
- Leverage DuckDB's columnar query engine

---

### Step 6: Validation (Smoke Test)

**Script:** `scripts/smoke_test.py`

**Purpose:** Verify data pipeline integrity

**Test cases:**

1. **Sector query test:**
   - Pull "Technology" sector from 2010-01-01 to 2015-12-31
   - Verify symbols returned match expected sector

2. **Data quality checks:**
   - Count: number of symbols retrieved
   - Count: number of rows returned
   - Coverage: missing date ranges per symbol
   - Display: first 5 rows of data

3. **Performance test:**
   - Measure query execution time
   - Verify acceptable performance (<1 second for typical queries)

---

## Deliverables

### 1. Data Storage
- **Location:** `data/clean/`
- **Format:** Partitioned Parquet dataset
- **Partitioning:** By year and month

### 2. Query Module
- **Module:** DuckDB query layer
- **Usage:** Used by app/backtest engine
- **Functions:** `get_symbols_by_sector()`, `get_bars()`

### 3. Metadata
- **File:** `metadata/symbols.csv`
- **Schema:** symbol, name, sector, industry
- **Minimum requirement:** symbol + sector columns

---

## Implementation Notes

### One-time Setup
- This is a one-time data ingestion
- No recurring update job needed
- Re-run only if universe or date range changes

### Priorities
1. **Robustness:** Implement logging + retry logic
2. **Query speed:** Optimize for fast read access
3. **Sector labels:** Acceptable to be minimal/imperfect

### Future Enhancements (Not Required)
- Incremental updates for new data
- Additional metadata fields
- Data quality monitoring
- Multiple data sources beyond yfinance
