# Agent First-Run Issues (and How to Avoid Them)

This note is for future Cursor agents working on this repo.

## Why scripts may fail on first run

Most failures have been setup/environment related rather than core logic bugs:

- Missing Python packages in the active environment (for example `yfinance`)
- Sandboxed execution differences (network/SSL/process restrictions)
- External provider quirks (Wikipedia/Yahoo transient errors, rate limits)
- Ticker-format mismatches (for example Yahoo often expects `BRK-B` not `BRK.B`)
- Cold-start path/setup issues (missing output directories, logs, cache)

## Required preflight checks (run before major scripts)

Run these from repo root:

```bash
python3 --version
python3 -c "import pandas, pyarrow, yfinance, duckdb, requests, bs4; print('deps_ok')"
ls metadata/symbols.csv
mkdir -p data/raw data/clean
```

If imports fail, install dependencies:

```bash
pip3 install -r requirements.txt
```

If `pip` fails with SSL certificate verification errors on macOS, install with trusted hosts:

```bash
python3 -m pip install --user duckdb --trusted-host pypi.org --trusted-host files.pythonhosted.org
python3 -m pip install -r requirements.txt --trusted-host pypi.org --trusted-host files.pythonhosted.org
```

## Execution guidance for agents

- Prefer **small smoke tests first**, then full runs.
  - Example for Step 2:
    - `python3 scripts/ingest_yfinance.py --max-symbols 3 --start-date 2024-01-01 --end-date 2024-12-31 --format csv`
- Use idempotent flags when available (for example `--skip-existing`).
- Keep retries/backoff enabled for network scripts.
- Always inspect generated logs/artifacts before concluding failure:
  - `data/raw/ingest_failures.csv`
  - `data/raw/ingest_summary.json`

## Known data edge cases in this project

- Full Step 2 run produced empty data for:
  - `BRK.B`
  - `BF.B`

Likely fix: normalize Yahoo tickers for download (`.` to `-`) while preserving canonical symbol in output metadata.

## Debug order when something fails

1. Confirm dependency imports.
2. Confirm input files exist (for example `metadata/symbols.csv`).
3. Run smoke test with 1-3 symbols.
4. Check failure/summary files for exact cause.
5. Retry full run only after smoke test is clean.

