"""Data access layer over partitioned Parquet + symbols metadata.

Provides DuckDB-backed queries and compute_exploration_payload() to
produce the DataExplorationPayload shape expected by the frontend.
"""

from __future__ import annotations

import glob as globmod
from collections.abc import Sequence
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from alpha_agents.config import PARQUET_GLOB, SYMBOLS_CSV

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


class DataQueryWrapper:
    """DuckDB query layer with exploration payload computation."""

    def __init__(
        self,
        parquet_glob: str = PARQUET_GLOB,
        symbols_csv: str = SYMBOLS_CSV,
    ) -> None:
        self.parquet_glob = parquet_glob
        self.symbols_csv = symbols_csv
        self.conn = duckdb.connect(database=":memory:")
        self._bootstrap()

    def _bootstrap(self) -> None:
        if not globmod.glob(self.parquet_glob):
            raise FileNotFoundError(
                f"No parquet files matched glob: {self.parquet_glob}"
            )
        if not Path(self.symbols_csv).exists():
            raise FileNotFoundError(f"Symbols CSV not found: {self.symbols_csv}")

        pg = self.parquet_glob.replace("'", "''")
        sc = self.symbols_csv.replace("'", "''")

        self.conn.execute(f"""
            CREATE OR REPLACE TEMP VIEW prices AS
            SELECT
                CAST(symbol AS VARCHAR)   AS symbol,
                CAST(date AS VARCHAR)     AS date,
                CAST(open AS DOUBLE)      AS open,
                CAST(high AS DOUBLE)      AS high,
                CAST(low AS DOUBLE)       AS low,
                CAST(close AS DOUBLE)     AS close,
                CAST(adj_close AS DOUBLE) AS adj_close,
                CAST(volume AS BIGINT)    AS volume,
                CAST(year AS INTEGER)     AS year,
                CAST(month AS INTEGER)    AS month
            FROM read_parquet('{pg}', hive_partitioning=1);
        """)

        self.conn.execute(f"""
            CREATE OR REPLACE TEMP VIEW symbols_metadata AS
            SELECT
                TRIM(CAST(symbol AS VARCHAR)) AS symbol,
                CAST(name AS VARCHAR)         AS name,
                CAST(sector AS VARCHAR)       AS sector,
                CAST(industry AS VARCHAR)     AS industry
            FROM read_csv_auto('{sc}', HEADER=TRUE);
        """)

    def get_symbols_by_sector(self, sector: str) -> list[str]:
        df = self.conn.execute(
            "SELECT symbol FROM symbols_metadata WHERE lower(sector) = lower(?) ORDER BY symbol",
            [sector],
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
                raise ValueError(f"Invalid fields: {invalid}")
            select_cols = ", ".join(fields)
        else:
            select_cols = ", ".join(ALLOWED_BAR_FIELDS)

        start_year, end_year = int(start_date[:4]), int(end_date[:4])
        where = ["date BETWEEN ? AND ?", "year BETWEEN ? AND ?"]
        params: list[object] = [start_date, end_date, start_year, end_year]

        cleaned = [s.strip() for s in symbols if s and s.strip()]
        if cleaned:
            where.append(f"symbol IN ({', '.join(['?'] * len(cleaned))})")
            params.extend(cleaned)

        sql = f"SELECT {select_cols} FROM prices WHERE {' AND '.join(where)} ORDER BY date, symbol"
        return self.conn.execute(sql, params).fetchdf()

    def search_symbols(
        self,
        sector: str | None = None,
        industry: str | None = None,
        name_search: str | None = None,
    ) -> list[str]:
        """Flexible symbol search. Filters are AND-combined, ILIKE for fuzzy match."""
        where: list[str] = []
        params: list[object] = []

        if sector:
            where.append("lower(sector) = lower(?)")
            params.append(sector)
        if industry:
            where.append("industry ILIKE ?")
            params.append(f"%{industry}%")
        if name_search:
            where.append("(name ILIKE ? OR symbol ILIKE ?)")
            params.extend([f"%{name_search}%", f"%{name_search}%"])

        if not where:
            return []

        sql = f"SELECT symbol FROM symbols_metadata WHERE {' AND '.join(where)} ORDER BY symbol"
        df = self.conn.execute(sql, params).fetchdf()
        return df["symbol"].astype(str).tolist()

    def get_sectors(self) -> list[str]:
        df = self.conn.execute(
            "SELECT DISTINCT sector FROM symbols_metadata ORDER BY sector"
        ).fetchdf()
        return df["sector"].dropna().astype(str).tolist()

    def get_industries(self, sector: str | None = None) -> list[str]:
        if sector:
            df = self.conn.execute(
                "SELECT DISTINCT industry FROM symbols_metadata WHERE lower(sector) = lower(?) ORDER BY industry",
                [sector],
            ).fetchdf()
        else:
            df = self.conn.execute(
                "SELECT DISTINCT industry FROM symbols_metadata ORDER BY industry"
            ).fetchdf()
        return df["industry"].dropna().astype(str).tolist()

    def compute_exploration_payload(self, df: pd.DataFrame) -> dict:
        """Compute all fields for a DataExplorationPayload from a bars DataFrame.

        Returns a dict ready to be passed into DataExplorationPayload(**result).
        """
        if df.empty:
            return _empty_payload()

        symbols = sorted(df["symbol"].unique())
        dates = sorted(df["date"].unique())

        metrics = _compute_metrics(df, symbols, dates)
        price_trend = _compute_price_trend(df)
        returns_dist = _compute_returns_distribution(df)
        vol_series = _compute_volatility_series(df)
        top_movers = _compute_top_movers(df)

        return {
            "metrics": metrics,
            "priceTrend": price_trend,
            "returnsDistribution": returns_dist,
            "volatilitySeries": vol_series,
            "topMovers": top_movers,
        }


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

_TRADING_DAYS_PER_YEAR = 252


def _empty_payload() -> dict:
    return {
        "metrics": [],
        "priceTrend": [],
        "returnsDistribution": [],
        "volatilitySeries": [],
        "topMovers": [],
    }


def _compute_metrics(
    df: pd.DataFrame, symbols: list, dates: list
) -> list[dict[str, str]]:
    total_rows = len(df)
    row_label = (
        f"{total_rows / 1_000_000:.1f}M"
        if total_rows >= 1_000_000
        else f"{total_rows / 1_000:.0f}K"
    )

    missing_pct = df["adj_close"].isna().sum() / max(total_rows, 1) * 100

    return [
        {"label": "Companies", "value": str(len(symbols))},
        {"label": "Trading Days", "value": str(len(dates))},
        {"label": "Rows", "value": row_label},
        {"label": "Missingness", "value": f"{missing_pct:.1f}%"},
    ]


def _compute_price_trend(df: pd.DataFrame) -> list[dict]:
    """Monthly average adj_close across all symbols."""
    tmp = df[["date", "adj_close"]].copy()
    tmp["date"] = pd.to_datetime(tmp["date"], errors="coerce")
    tmp = tmp.dropna(subset=["date", "adj_close"])
    monthly = tmp.set_index("date").resample("ME")["adj_close"].mean()
    return [
        {"label": dt.strftime("%Y-%m"), "value": round(float(val), 2)}
        for dt, val in monthly.items()
        if not np.isnan(val)
    ]


def _compute_returns_distribution(df: pd.DataFrame) -> list[dict]:
    """Histogram of daily returns across all symbols."""
    tmp = df[["symbol", "date", "adj_close"]].copy()
    tmp = tmp.sort_values(["symbol", "date"])
    tmp["ret"] = tmp.groupby("symbol")["adj_close"].pct_change()
    returns = tmp["ret"].dropna()

    if returns.empty:
        return []

    bins = [-0.10, -0.06, -0.04, -0.02, -0.01, 0.0, 0.01, 0.02, 0.04, 0.06, 0.10]
    labels = ["-10%", "-6%", "-4%", "-2%", "-1%", "0%", "1%", "2%", "4%", "6%"]
    counts, _ = np.histogram(returns.clip(-0.10, 0.10), bins=bins)
    return [{"label": lab, "value": int(cnt)} for lab, cnt in zip(labels, counts)]


def _compute_volatility_series(df: pd.DataFrame) -> list[dict]:
    """Monthly annualized volatility (std of daily returns, annualized)."""
    tmp = df[["symbol", "date", "adj_close"]].copy()
    tmp = tmp.sort_values(["symbol", "date"])
    tmp["ret"] = tmp.groupby("symbol")["adj_close"].pct_change()
    tmp["date"] = pd.to_datetime(tmp["date"], errors="coerce")
    tmp = tmp.dropna(subset=["date", "ret"])

    monthly_vol = (
        tmp.set_index("date")
        .resample("ME")["ret"]
        .std()
        .multiply(np.sqrt(_TRADING_DAYS_PER_YEAR))
    )
    return [
        {"label": dt.strftime("%Y-%m"), "value": round(float(val), 4)}
        for dt, val in monthly_vol.items()
        if not np.isnan(val)
    ]


def compact_exploration_context(payload: dict) -> dict:
    """Distill an exploration payload into a compact dict for LLM context."""
    price_trend = payload.get("priceTrend", [])
    trend_context: dict = {}
    if price_trend:
        start = price_trend[0]
        end = price_trend[-1]
        start_value = float(start.get("value", 0.0))
        end_value = float(end.get("value", 0.0))
        change_pct = (
            ((end_value - start_value) / start_value * 100) if start_value else 0.0
        )
        trend_context = {
            "start": start,
            "end": end,
            "changePct": round(change_pct, 2),
        }

    movers = payload.get("topMovers", [])
    gainers = [m for m in movers if float(m.get("returnPct", 0.0)) >= 0][:5]
    losers = sorted(
        [m for m in movers if float(m.get("returnPct", 0.0)) < 0],
        key=lambda m: float(m.get("returnPct", 0.0)),
    )[:5]

    return {
        "metrics": payload.get("metrics", []),
        "generalTrend": trend_context,
        "topGainers": gainers,
        "worstMovers": losers,
        "volatilityTail": payload.get("volatilitySeries", [])[-12:],
    }


def _compute_top_movers(df: pd.DataFrame, n: int = 10) -> list[dict]:
    """Top gainers and losers by total return over the period."""
    tmp = df[["symbol", "date", "adj_close"]].copy()
    tmp = tmp.sort_values(["symbol", "date"])

    first = tmp.groupby("symbol")["adj_close"].first()
    last = tmp.groupby("symbol")["adj_close"].last()
    total_return = ((last - first) / first * 100).dropna()

    if total_return.empty:
        return []

    sorted_ret = total_return.sort_values(ascending=False)
    gainers = sorted_ret.head(n)
    losers = sorted_ret.tail(n)
    combined = pd.concat([gainers, losers]).drop_duplicates()
    combined = combined.sort_values(ascending=False)

    return [
        {"symbol": str(sym), "returnPct": round(float(ret), 1)}
        for sym, ret in combined.items()
    ]
