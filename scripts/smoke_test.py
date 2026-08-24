#!/usr/bin/env python3
"""
Step 6: Validation smoke test for the local parquet + DuckDB query layer.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd
from query_duckdb import DuckDBPriceQuery

DEFAULT_SECTOR = "Information Technology"
DEFAULT_START_DATE = "2010-01-01"
DEFAULT_END_DATE = "2015-12-31"
DEFAULT_REPORT_JSON = "data/clean/smoke_test_report.json"


@dataclass
class SmokeSummary:
    sector: str
    start_date: str
    end_date: str
    symbols_requested: int
    symbols_retrieved: int
    rows_retrieved: int
    missingness_ratio_max: float
    performance_seconds: float
    performance_target_seconds: float
    performance_target_met: bool
    status: str
    notes: list[str]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run pipeline smoke tests")
    parser.add_argument("--sector", default=DEFAULT_SECTOR, help="Sector to test")
    parser.add_argument(
        "--start-date", default=DEFAULT_START_DATE, help="Start date YYYY-MM-DD"
    )
    parser.add_argument(
        "--end-date", default=DEFAULT_END_DATE, help="End date YYYY-MM-DD"
    )
    parser.add_argument(
        "--parquet-glob",
        default="data/clean/year=*/month=*/*.parquet",
        help="Parquet glob",
    )
    parser.add_argument(
        "--symbols-csv", default="metadata/symbols.csv", help="Symbols metadata CSV"
    )
    parser.add_argument(
        "--performance-target-seconds",
        type=float,
        default=1.0,
        help="Target query duration",
    )
    parser.add_argument(
        "--report-json", default=DEFAULT_REPORT_JSON, help="Output report JSON path"
    )
    parser.add_argument(
        "--print-head", type=int, default=5, help="Rows to print from query output"
    )
    return parser.parse_args()


def compute_missingness(df: pd.DataFrame) -> tuple[dict[str, float], int]:
    if df.empty:
        return {}, 0

    all_dates = sorted(df["date"].dropna().unique().tolist())
    reference_days = int(len(all_dates))
    if reference_days == 0:
        return {}, 0

    date_to_idx = {d: i for i, d in enumerate(all_dates)}
    missingness: dict[str, float] = {}
    for symbol, group in df.groupby("symbol"):
        symbol_dates = sorted(group["date"].dropna().unique().tolist())
        if not symbol_dates:
            missingness[str(symbol)] = 1.0
            continue
        start_idx = date_to_idx[symbol_dates[0]]
        end_idx = date_to_idx[symbol_dates[-1]]
        expected_in_active_window = (end_idx - start_idx) + 1
        observed = len(symbol_dates)
        if expected_in_active_window <= 0:
            missingness[str(symbol)] = 1.0
            continue
        missingness[str(symbol)] = 1.0 - (observed / expected_in_active_window)

    return missingness, reference_days


def write_report(path: str, payload: dict) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> int:
    args = parse_args()
    notes: list[str] = []

    query = DuckDBPriceQuery(
        parquet_glob=args.parquet_glob, symbols_csv=args.symbols_csv
    )

    expected_symbols_df = pd.read_csv(args.symbols_csv)
    expected_symbols = (
        expected_symbols_df.loc[
            expected_symbols_df["sector"].astype(str).str.lower()
            == args.sector.lower(),
            "symbol",
        ]
        .dropna()
        .astype(str)
        .str.strip()
        .tolist()
    )
    expected_set = set(expected_symbols)

    symbols = query.get_symbols_by_sector(args.sector)
    symbols_set = set(symbols)

    missing_from_query = sorted(expected_set - symbols_set)
    unexpected_in_query = sorted(symbols_set - expected_set)
    if missing_from_query:
        notes.append(f"Missing symbols from sector lookup: {len(missing_from_query)}")
    if unexpected_in_query:
        notes.append(f"Unexpected symbols in sector lookup: {len(unexpected_in_query)}")

    bars_df = query.get_bars(
        symbols=symbols,
        start_date=args.start_date,
        end_date=args.end_date,
        fields=None,
    )

    missingness_by_symbol, reference_days = compute_missingness(bars_df)
    max_missingness = (
        max(missingness_by_symbol.values()) if missingness_by_symbol else 1.0
    )

    # Warm up once so timing is query-focused, not initialization-focused.
    _ = query.get_bars(
        symbols=symbols[: min(20, len(symbols))],
        start_date=args.start_date,
        end_date=args.end_date,
        fields=["symbol", "date", "adj_close"],
    )
    t0 = time.perf_counter()
    perf_df = query.get_bars(
        symbols=symbols[: min(20, len(symbols))],
        start_date=args.start_date,
        end_date=args.end_date,
        fields=["symbol", "date", "adj_close"],
    )
    elapsed = time.perf_counter() - t0
    perf_ok = elapsed <= args.performance_target_seconds

    status = "pass"
    if missing_from_query or unexpected_in_query or bars_df.empty:
        status = "fail"
    elif not perf_ok:
        status = "warn"
        notes.append(
            f"Performance target not met: {elapsed:.4f}s > {args.performance_target_seconds:.4f}s"
        )

    report = SmokeSummary(
        sector=args.sector,
        start_date=args.start_date,
        end_date=args.end_date,
        symbols_requested=len(expected_set),
        symbols_retrieved=len(symbols),
        rows_retrieved=int(len(bars_df)),
        missingness_ratio_max=float(max_missingness),
        performance_seconds=float(elapsed),
        performance_target_seconds=float(args.performance_target_seconds),
        performance_target_met=bool(perf_ok),
        status=status,
        notes=notes,
    )

    payload = asdict(report)
    payload["reference_trading_days_in_slice"] = reference_days
    payload["top_missing_symbols"] = sorted(
        missingness_by_symbol.items(), key=lambda kv: kv[1], reverse=True
    )[:10]
    payload["sample_rows"] = bars_df.head(args.print_head).to_dict(orient="records")
    payload["performance_rows"] = int(len(perf_df))

    write_report(args.report_json, payload)

    print("Smoke test complete")
    print(f"Status: {status}")
    print(f"Sector: {args.sector}")
    print(f"Date range: {args.start_date} -> {args.end_date}")
    print(f"Symbols requested/retrieved: {len(expected_set)}/{len(symbols)}")
    print(f"Rows retrieved: {len(bars_df)}")
    print(f"Reference trading days: {reference_days}")
    print(f"Max missingness ratio: {max_missingness:.4f}")
    print(
        "Performance query: "
        f"{elapsed:.4f}s (target <= {args.performance_target_seconds:.4f}s, rows={len(perf_df)})"
    )
    if args.print_head > 0 and not bars_df.empty:
        print("\nSample rows:")
        print(bars_df.head(args.print_head).to_string(index=False))
    print(f"\nReport JSON: {args.report_json}")

    if status == "fail":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
