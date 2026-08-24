#!/usr/bin/env python3
"""
Step 2: One-time ingest from yfinance.

Reads symbols from metadata/symbols.csv, downloads daily OHLCV + Adj Close,
and writes one file per symbol to data/raw/.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import yfinance as yf

DEFAULT_SYMBOLS_CSV = Path("metadata/symbols.csv")
DEFAULT_RAW_DIR = Path("data/raw")
DEFAULT_FAILURES_CSV = Path("data/raw/ingest_failures.csv")
DEFAULT_SUMMARY_JSON = Path("data/raw/ingest_summary.json")
REQUIRED_COLUMNS = ["Date", "Open", "High", "Low", "Close", "Adj Close", "Volume"]


@dataclass
class IngestResult:
    symbol: str
    status: str
    rows: int
    output_file: str
    error: str = ""
    attempts: int = 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download historical OHLCV data from yfinance"
    )
    parser.add_argument(
        "--symbols-csv", default=str(DEFAULT_SYMBOLS_CSV), help="Path to symbols CSV"
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_RAW_DIR),
        help="Directory for per-symbol outputs",
    )
    parser.add_argument(
        "--start-date", default="2010-01-01", help="Start date (YYYY-MM-DD)"
    )
    parser.add_argument(
        "--end-date",
        default=date.today().isoformat(),
        help="End date (YYYY-MM-DD, exclusive per yfinance behavior)",
    )
    parser.add_argument(
        "--format",
        choices=["parquet", "csv"],
        default="parquet",
        help="Output format for per-symbol files",
    )
    parser.add_argument(
        "--max-symbols",
        type=int,
        default=0,
        help="Optional limit for test runs (0 = no limit)",
    )
    parser.add_argument(
        "--retries", type=int, default=3, help="Retry attempts per symbol"
    )
    parser.add_argument(
        "--retry-delay-seconds", type=float, default=2.0, help="Base retry delay"
    )
    parser.add_argument(
        "--failures-csv",
        default=str(DEFAULT_FAILURES_CSV),
        help="Path for failures log CSV",
    )
    parser.add_argument(
        "--summary-json",
        default=str(DEFAULT_SUMMARY_JSON),
        help="Path for summary JSON",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip symbols if output file already exists",
    )
    return parser.parse_args()


def read_symbols(symbols_csv_path: Path, max_symbols: int) -> list[str]:
    if not symbols_csv_path.exists():
        raise FileNotFoundError(f"Symbols CSV not found: {symbols_csv_path}")

    df = pd.read_csv(symbols_csv_path)
    if "symbol" not in df.columns:
        raise ValueError(f"'symbol' column missing in {symbols_csv_path}")

    symbols = (
        df["symbol"]
        .dropna()
        .astype(str)
        .str.strip()
        .replace("", pd.NA)
        .dropna()
        .tolist()
    )

    # Preserve order but deduplicate
    symbols = list(dict.fromkeys(symbols))
    if max_symbols > 0:
        symbols = symbols[:max_symbols]
    return symbols


def normalize_price_df(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(
            columns=[
                "date",
                "open",
                "high",
                "low",
                "close",
                "adj_close",
                "volume",
                "symbol",
            ]
        )

    if isinstance(df.columns, pd.MultiIndex):
        # Defensive flattening in case of unexpected multi-index columns.
        df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Missing expected columns: {missing}")

    out = df[REQUIRED_COLUMNS].copy()
    out = out.rename(
        columns={
            "Date": "date",
            "Open": "open",
            "High": "high",
            "Low": "low",
            "Close": "close",
            "Adj Close": "adj_close",
            "Volume": "volume",
        }
    )

    # Ensure date column is regular column, not index.
    if "date" not in out.columns:
        out = out.reset_index()
        out = out.rename(columns={"Date": "date"})

    out["date"] = pd.to_datetime(out["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    out["symbol"] = symbol
    out = (
        out.dropna(subset=["date"])
        .sort_values("date")
        .drop_duplicates(subset=["date"], keep="last")
    )
    return out


def download_symbol(
    symbol: str,
    start_date: str,
    end_date: str,
    retries: int,
    retry_delay_seconds: float,
) -> tuple[pd.DataFrame, int]:
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            print(f"[{symbol}] Download attempt {attempt}/{retries}")
            raw = yf.download(
                symbol,
                start=start_date,
                end=end_date,
                interval="1d",
                auto_adjust=False,
                progress=False,
                threads=False,
            )

            # yfinance returns Date as index; standardize before normalization.
            raw = raw.reset_index()
            normalized = normalize_price_df(raw, symbol)
            return normalized, attempt
        except Exception as exc:  # keep retrying on any transient failure
            last_error = exc
            if attempt < retries:
                sleep_seconds = retry_delay_seconds * attempt
                print(
                    f"[{symbol}] Attempt {attempt} failed: {exc}. Retrying in {sleep_seconds:.1f}s..."
                )
                time.sleep(sleep_seconds)

    assert last_error is not None
    raise RuntimeError(
        f"Failed to download {symbol} after {retries} attempts: {last_error}"
    )


def write_symbol_file(
    df: pd.DataFrame, symbol: str, output_dir: Path, output_format: str
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    if output_format == "parquet":
        output_path = output_dir / f"{symbol}.parquet"
        df.to_parquet(output_path, index=False)
    else:
        output_path = output_dir / f"{symbol}.csv"
        df.to_csv(output_path, index=False)
    return output_path


def append_failures_csv(results: list[IngestResult], failures_csv: Path) -> None:
    failures = [r for r in results if r.status != "success"]
    failures_csv.parent.mkdir(parents=True, exist_ok=True)
    with failures_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["symbol", "status", "rows", "output_file", "error", "attempts"],
        )
        writer.writeheader()
        for failure in failures:
            writer.writerow(asdict(failure))


def write_summary_json(
    results: list[IngestResult], summary_json: Path, start_date: str, end_date: str
) -> None:
    summary_json.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "start_date": start_date,
        "end_date": end_date,
        "total_symbols": len(results),
        "successful_symbols": sum(1 for r in results if r.status == "success"),
        "failed_symbols": sum(1 for r in results if r.status != "success"),
        "total_rows_downloaded": int(sum(r.rows for r in results)),
        "results": [asdict(r) for r in results],
    }
    summary_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> int:
    args = parse_args()

    symbols_csv = Path(args.symbols_csv)
    output_dir = Path(args.output_dir)
    failures_csv = Path(args.failures_csv)
    summary_json = Path(args.summary_json)

    print("Starting yfinance ingestion")
    print(f"Symbols CSV: {symbols_csv}")
    print(f"Output dir : {output_dir}")
    print(f"Date range : {args.start_date} -> {args.end_date}")
    print(f"Format     : {args.format}")

    try:
        symbols = read_symbols(symbols_csv, args.max_symbols)
    except Exception as exc:
        print(f"Unable to read symbols: {exc}", file=sys.stderr)
        return 1

    print(f"Loaded {len(symbols)} symbols")
    if not symbols:
        print("No symbols to ingest", file=sys.stderr)
        return 1

    results: list[IngestResult] = []

    for idx, symbol in enumerate(symbols, start=1):
        output_file = (
            output_dir / f"{symbol}.{'parquet' if args.format == 'parquet' else 'csv'}"
        )
        print(f"\n[{idx}/{len(symbols)}] Processing {symbol}")

        if args.skip_existing and output_file.exists():
            print(f"[{symbol}] Skipping existing file: {output_file}")
            results.append(
                IngestResult(
                    symbol=symbol,
                    status="skipped",
                    rows=0,
                    output_file=str(output_file),
                    attempts=0,
                )
            )
            continue

        try:
            df, attempts = download_symbol(
                symbol=symbol,
                start_date=args.start_date,
                end_date=args.end_date,
                retries=args.retries,
                retry_delay_seconds=args.retry_delay_seconds,
            )

            if df.empty:
                results.append(
                    IngestResult(
                        symbol=symbol,
                        status="empty",
                        rows=0,
                        output_file=str(output_file),
                        error="No rows returned from yfinance",
                        attempts=attempts,
                    )
                )
                print(f"[{symbol}] No data returned")
                continue

            written_path = write_symbol_file(
                df=df, symbol=symbol, output_dir=output_dir, output_format=args.format
            )
            results.append(
                IngestResult(
                    symbol=symbol,
                    status="success",
                    rows=len(df),
                    output_file=str(written_path),
                    attempts=attempts,
                )
            )
            print(f"[{symbol}] Wrote {len(df)} rows -> {written_path}")
        except Exception as exc:
            results.append(
                IngestResult(
                    symbol=symbol,
                    status="failed",
                    rows=0,
                    output_file=str(output_file),
                    error=str(exc),
                    attempts=args.retries,
                )
            )
            print(f"[{symbol}] FAILED: {exc}")

    append_failures_csv(results, failures_csv)
    write_summary_json(results, summary_json, args.start_date, args.end_date)

    success_count = sum(1 for r in results if r.status == "success")
    failed_count = sum(1 for r in results if r.status == "failed")
    empty_count = sum(1 for r in results if r.status == "empty")
    skipped_count = sum(1 for r in results if r.status == "skipped")

    print("\nIngest complete")
    print(f"Success: {success_count}")
    print(f"Failed : {failed_count}")
    print(f"Empty  : {empty_count}")
    print(f"Skipped: {skipped_count}")
    print(f"Failures log: {failures_csv}")
    print(f"Summary JSON: {summary_json}")

    return 0 if failed_count == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
