#!/usr/bin/env python3
"""
Step 5: DuckDB query layer over partitioned parquet + symbols metadata.
"""

from __future__ import annotations

import argparse
import glob
from collections.abc import Sequence
from pathlib import Path

import duckdb
import pandas as pd

DEFAULT_DATA_GLOB = "data/clean/year=*/month=*/*.parquet"
DEFAULT_SYMBOLS_CSV = "metadata/symbols.csv"
ALLOWED_BAR_FIELDS = [
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "adj_close",
    "volume",
]


class DuckDBPriceQuery:
    def __init__(
        self,
        parquet_glob: str = DEFAULT_DATA_GLOB,
        symbols_csv: str = DEFAULT_SYMBOLS_CSV,
    ):
        self.parquet_glob = parquet_glob
        self.symbols_csv = symbols_csv
        self.conn = duckdb.connect(database=":memory:")
        self._bootstrap()

    def _bootstrap(self) -> None:
        symbols_path = Path(self.symbols_csv)
        if not glob.glob(self.parquet_glob):
            raise FileNotFoundError(
                f"No parquet files matched glob: {self.parquet_glob}"
            )
        if not symbols_path.exists():
            raise FileNotFoundError(f"Symbols CSV not found: {self.symbols_csv}")

        parquet_glob_sql = self.parquet_glob.replace("'", "''")
        symbols_csv_sql = self.symbols_csv.replace("'", "''")

        self.conn.execute(
            f"""
            CREATE OR REPLACE TEMP VIEW prices AS
            SELECT
                CAST(symbol AS VARCHAR) AS symbol,
                CAST(date AS VARCHAR) AS date,
                CAST(open AS DOUBLE) AS open,
                CAST(high AS DOUBLE) AS high,
                CAST(low AS DOUBLE) AS low,
                CAST(close AS DOUBLE) AS close,
                CAST(adj_close AS DOUBLE) AS adj_close,
                CAST(volume AS BIGINT) AS volume,
                CAST(year AS INTEGER) AS year,
                CAST(month AS INTEGER) AS month
            FROM read_parquet('{parquet_glob_sql}', hive_partitioning=1);
            """
        )

        self.conn.execute(
            f"""
            CREATE OR REPLACE TEMP VIEW symbols_metadata AS
            SELECT
                TRIM(CAST(symbol AS VARCHAR)) AS symbol,
                CAST(name AS VARCHAR) AS name,
                CAST(sector AS VARCHAR) AS sector,
                CAST(industry AS VARCHAR) AS industry
            FROM read_csv_auto('{symbols_csv_sql}', HEADER=TRUE);
            """
        )

    def get_symbols_by_sector(self, sector_name: str) -> list[str]:
        df = self.conn.execute(
            """
            SELECT symbol
            FROM symbols_metadata
            WHERE lower(sector) = lower(?)
            ORDER BY symbol;
            """,
            [sector_name],
        ).fetchdf()
        return df["symbol"].astype(str).tolist()

    def get_bars(
        self,
        symbols: Sequence[str],
        start_date: str,
        end_date: str,
        fields: Sequence[str] | None = None,
    ) -> pd.DataFrame:
        if fields:
            invalid = [f for f in fields if f not in ALLOWED_BAR_FIELDS]
            if invalid:
                raise ValueError(f"Invalid fields requested: {invalid}")
            select_cols = ", ".join(fields)
        else:
            select_cols = ", ".join(ALLOWED_BAR_FIELDS)

        start_year = int(start_date[:4])
        end_year = int(end_date[:4])
        where_clauses = [
            "date BETWEEN ? AND ?",
            "year BETWEEN ? AND ?",
        ]
        params: list[object] = [start_date, end_date, start_year, end_year]

        cleaned_symbols = [s.strip() for s in symbols if s and s.strip()]
        if cleaned_symbols:
            placeholders = ", ".join(["?"] * len(cleaned_symbols))
            where_clauses.append(f"symbol IN ({placeholders})")
            params.extend(cleaned_symbols)

        query = f"""
            SELECT {select_cols}
            FROM prices
            WHERE {" AND ".join(where_clauses)}
            ORDER BY date, symbol
        """
        return self.conn.execute(query, params).fetchdf()


def _parse_csv_list(raw: str) -> list[str]:
    return [x.strip() for x in raw.split(",") if x.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="DuckDB query helpers for kquant parquet data"
    )
    parser.add_argument(
        "--parquet-glob",
        default=DEFAULT_DATA_GLOB,
        help="Parquet glob for partitioned dataset",
    )
    parser.add_argument(
        "--symbols-csv",
        default=DEFAULT_SYMBOLS_CSV,
        help="Path to symbols metadata CSV",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    sector_parser = subparsers.add_parser(
        "symbols-by-sector", help="List symbols in a sector"
    )
    sector_parser.add_argument(
        "--sector", required=True, help="Sector name, e.g. Information Technology"
    )

    bars_parser = subparsers.add_parser("bars", help="Query bars by symbols/date range")
    bars_parser.add_argument(
        "--start-date", required=True, help="Start date YYYY-MM-DD"
    )
    bars_parser.add_argument("--end-date", required=True, help="End date YYYY-MM-DD")
    bars_parser.add_argument(
        "--symbols", default="", help="Comma-separated symbols, e.g. AAPL,MSFT"
    )
    bars_parser.add_argument(
        "--sector", default="", help="Optional sector to derive symbols from metadata"
    )
    bars_parser.add_argument(
        "--fields", default="", help="Optional comma-separated fields"
    )
    bars_parser.add_argument("--limit", type=int, default=20, help="Rows to print")

    return parser


def main() -> int:
    args = build_parser().parse_args()
    query_layer = DuckDBPriceQuery(
        parquet_glob=args.parquet_glob, symbols_csv=args.symbols_csv
    )

    if args.command == "symbols-by-sector":
        symbols = query_layer.get_symbols_by_sector(args.sector)
        print(f"Sector: {args.sector}")
        print(f"Symbols: {len(symbols)}")
        print(",".join(symbols))
        return 0

    if args.command == "bars":
        symbols = _parse_csv_list(args.symbols)
        if args.sector:
            symbols = query_layer.get_symbols_by_sector(args.sector)
            print(f"Using sector '{args.sector}' symbols: {len(symbols)}")
        fields = _parse_csv_list(args.fields) if args.fields else None

        df = query_layer.get_bars(
            symbols=symbols,
            start_date=args.start_date,
            end_date=args.end_date,
            fields=fields,
        )
        print(f"Rows: {len(df)}")
        print(df.head(args.limit).to_string(index=False))
        return 0

    raise RuntimeError(f"Unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
