#!/usr/bin/env python3
"""
Step 3: Clean and normalize raw yfinance symbol files.

Reads `data/raw/*.parquet` or `data/raw/*.csv`, standardizes schema and dtypes,
applies basic data quality rules, and writes a single cleaned parquet file.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds

DEFAULT_INPUT_DIR = Path("data/raw")
DEFAULT_OUTPUT_PARQUET = Path("data/clean/normalized_prices.parquet")
DEFAULT_PARTITIONED_OUTPUT_DIR = Path("data/clean")
DEFAULT_SUMMARY_JSON = Path("data/clean/clean_summary.json")
EXPECTED_COLUMNS = [
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "adj_close",
    "volume",
]
FLOAT_COLUMNS = ["open", "high", "low", "close", "adj_close"]
INT_COLUMNS = ["volume"]


@dataclass
class SymbolCleanResult:
    symbol: str
    status: str
    rows_in: int
    rows_out: int
    duplicates_dropped: int
    null_dates_dropped: int
    file: str
    error: str = ""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Clean and normalize raw OHLCV files")
    parser.add_argument(
        "--input-dir", default=str(DEFAULT_INPUT_DIR), help="Raw input directory"
    )
    parser.add_argument(
        "--output-parquet",
        default=str(DEFAULT_OUTPUT_PARQUET),
        help="Cleaned output parquet path",
    )
    parser.add_argument(
        "--partitioned-output-dir",
        default=str(DEFAULT_PARTITIONED_OUTPUT_DIR),
        help="Directory for partitioned parquet output (year=YYYY/month=MM)",
    )
    parser.add_argument(
        "--summary-json",
        default=str(DEFAULT_SUMMARY_JSON),
        help="Path for cleaning summary JSON",
    )
    parser.add_argument(
        "--skip-partitioned-write",
        action="store_true",
        help="Skip partitioned parquet output (Step 4)",
    )
    parser.add_argument(
        "--max-symbols",
        type=int,
        default=0,
        help="Optional limit for test runs (0 = no limit)",
    )
    return parser.parse_args()


def _normalize_colname(name: str) -> str:
    return name.strip().lower().replace(" ", "_")


def _build_rename_map(columns: Iterable[str]) -> dict[str, str]:
    rename_map: dict[str, str] = {}
    for col in columns:
        key = _normalize_colname(col)
        if key == "adj_close":
            rename_map[col] = "adj_close"
        elif key in {"date", "symbol", "open", "high", "low", "close", "volume"}:
            rename_map[col] = key
    return rename_map


def normalize_symbol_df(
    df: pd.DataFrame, fallback_symbol: str
) -> tuple[pd.DataFrame, int, int]:
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]

    rename_map = _build_rename_map(df.columns)
    out = df.rename(columns=rename_map).copy()

    missing = [c for c in EXPECTED_COLUMNS if c not in out.columns]
    if missing:
        raise ValueError(f"Missing expected columns after normalization: {missing}")

    out = out[EXPECTED_COLUMNS].copy()

    out["symbol"] = out["symbol"].astype("string").fillna("").str.strip()
    if fallback_symbol:
        out.loc[out["symbol"] == "", "symbol"] = fallback_symbol

    out["date"] = pd.to_datetime(out["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    null_dates_dropped = int(out["date"].isna().sum())
    out = out.dropna(subset=["date"])

    for col in FLOAT_COLUMNS:
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")

    for col in INT_COLUMNS:
        # Keep nullable integer to avoid coercing missing values to 0.
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("Int64")

    before_dedup = len(out)
    out = out.sort_values(["symbol", "date"]).drop_duplicates(
        subset=["symbol", "date"], keep="last"
    )
    duplicates_dropped = int(before_dedup - len(out))

    out = out.reset_index(drop=True)
    return out, duplicates_dropped, null_dates_dropped


def load_raw_file(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".parquet":
        return pd.read_parquet(path)
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    raise ValueError(f"Unsupported file extension: {path.suffix}")


def discover_input_files(input_dir: Path) -> list[Path]:
    parquet_files = sorted(input_dir.glob("*.parquet"))
    csv_files = sorted(input_dir.glob("*.csv"))
    files = [
        p for p in parquet_files + csv_files if p.name not in {"ingest_failures.csv"}
    ]
    return files


def write_summary(summary_path: Path, payload: dict) -> None:
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _remove_existing_partition_dirs(base_dir: Path) -> int:
    removed = 0
    for year_dir in base_dir.glob("year=*"):
        if year_dir.is_dir():
            shutil.rmtree(year_dir)
            removed += 1
    return removed


def write_partitioned_dataset(df: pd.DataFrame, output_dir: Path) -> tuple[int, int]:
    output_dir.mkdir(parents=True, exist_ok=True)
    removed_dirs = _remove_existing_partition_dirs(output_dir)

    tmp = df.copy()
    date_ts = pd.to_datetime(tmp["date"], format="%Y-%m-%d", errors="coerce")
    if date_ts.isna().any():
        raise ValueError("Found invalid date values while building partition keys")

    tmp["year"] = date_ts.dt.strftime("%Y")
    tmp["month"] = date_ts.dt.strftime("%m")

    table = pa.Table.from_pandas(tmp, preserve_index=False)
    ds.write_dataset(
        table,
        base_dir=str(output_dir),
        format="parquet",
        partitioning=ds.partitioning(
            pa.schema([("year", pa.string()), ("month", pa.string())]), flavor="hive"
        ),
        existing_data_behavior="delete_matching",
        basename_template="part-{i}.parquet",
    )
    return removed_dirs, len(table)


def main() -> int:
    args = parse_args()
    input_dir = Path(args.input_dir)
    output_parquet = Path(args.output_parquet)
    partitioned_output_dir = Path(args.partitioned_output_dir)
    summary_json = Path(args.summary_json)

    if not input_dir.exists():
        print(f"Input directory not found: {input_dir}", file=sys.stderr)
        return 1

    files = discover_input_files(input_dir)
    if args.max_symbols > 0:
        files = files[: args.max_symbols]

    if not files:
        print(f"No raw symbol files found in: {input_dir}", file=sys.stderr)
        return 1

    print(f"Cleaning {len(files)} files from {input_dir}")

    cleaned_frames: list[pd.DataFrame] = []
    results: list[SymbolCleanResult] = []

    for idx, path in enumerate(files, start=1):
        symbol = path.stem
        print(f"[{idx}/{len(files)}] {symbol}")
        try:
            raw_df = load_raw_file(path)
            cleaned_df, duplicates_dropped, null_dates_dropped = normalize_symbol_df(
                raw_df, fallback_symbol=symbol
            )

            if cleaned_df.empty:
                results.append(
                    SymbolCleanResult(
                        symbol=symbol,
                        status="empty",
                        rows_in=len(raw_df),
                        rows_out=0,
                        duplicates_dropped=duplicates_dropped,
                        null_dates_dropped=null_dates_dropped,
                        file=str(path),
                        error="No rows remaining after cleaning",
                    )
                )
                continue

            cleaned_frames.append(cleaned_df)
            results.append(
                SymbolCleanResult(
                    symbol=symbol,
                    status="success",
                    rows_in=len(raw_df),
                    rows_out=len(cleaned_df),
                    duplicates_dropped=duplicates_dropped,
                    null_dates_dropped=null_dates_dropped,
                    file=str(path),
                )
            )
        except Exception as exc:
            results.append(
                SymbolCleanResult(
                    symbol=symbol,
                    status="failed",
                    rows_in=0,
                    rows_out=0,
                    duplicates_dropped=0,
                    null_dates_dropped=0,
                    file=str(path),
                    error=str(exc),
                )
            )
            print(f"[{symbol}] FAILED: {exc}")

    if not cleaned_frames:
        print("No cleaned frames to write", file=sys.stderr)
        return 2

    combined = pd.concat(cleaned_frames, ignore_index=True)
    combined = combined.sort_values(["symbol", "date"]).drop_duplicates(
        subset=["symbol", "date"], keep="last"
    )
    combined = combined.reset_index(drop=True)

    # Final schema enforcement at dataset level.
    combined = combined[EXPECTED_COLUMNS].copy()
    for col in FLOAT_COLUMNS:
        combined[col] = combined[col].astype("float64")
    for col in INT_COLUMNS:
        combined[col] = combined[col].astype("Int64")

    output_parquet.parent.mkdir(parents=True, exist_ok=True)
    combined.to_parquet(output_parquet, index=False)

    partition_rows_written = 0
    removed_partition_dirs = 0
    if not args.skip_partitioned_write:
        removed_partition_dirs, partition_rows_written = write_partitioned_dataset(
            combined, partitioned_output_dir
        )

    total_success = sum(1 for r in results if r.status == "success")
    total_failed = sum(1 for r in results if r.status == "failed")
    total_empty = sum(1 for r in results if r.status == "empty")

    payload = {
        "input_dir": str(input_dir),
        "output_parquet": str(output_parquet),
        "partitioned_output_dir": str(partitioned_output_dir),
        "partitioned_write_enabled": not args.skip_partitioned_write,
        "partition_rows_written": int(partition_rows_written),
        "partition_year_dirs_removed_before_write": int(removed_partition_dirs),
        "files_seen": len(files),
        "successful_symbols": total_success,
        "failed_symbols": total_failed,
        "empty_symbols": total_empty,
        "rows_in_total": int(sum(r.rows_in for r in results if r.status == "success")),
        "rows_out_total": int(len(combined)),
        "duplicates_dropped_total": int(sum(r.duplicates_dropped for r in results)),
        "null_dates_dropped_total": int(sum(r.null_dates_dropped for r in results)),
        "results": [asdict(r) for r in results],
    }
    write_summary(summary_json, payload)

    print("\nClean + normalize complete")
    print(f"Output parquet: {output_parquet}")
    if args.skip_partitioned_write:
        print("Partitioned output: skipped")
    else:
        print(f"Partitioned output dir: {partitioned_output_dir}")
    print(f"Summary JSON  : {summary_json}")
    print(f"Symbols success/failed/empty: {total_success}/{total_failed}/{total_empty}")
    print(f"Rows out total: {len(combined)}")

    return 0 if total_failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
