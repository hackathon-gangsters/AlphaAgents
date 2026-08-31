"""Symbol catalog for search-as-you-type ticker discovery.

Loads the shared universe CSV (``symbol,name,sector,industry``) once and offers
a ranked substring search.  Missing/unreadable CSV degrades to an empty catalog
so the endpoint never 500s (the price scan itself accepts any yfinance symbol).
"""

from __future__ import annotations

import csv
import logging
from functools import lru_cache
from pathlib import Path

from agent_runtime.config import SYMBOLS_CSV

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _catalog() -> list[dict[str, str]]:
    """Read the universe CSV once; return [] if it is absent/unreadable."""
    path = Path(SYMBOLS_CSV)
    if not path.exists():
        logger.warning("symbols catalog missing at %s", path)
        return []
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            rows = [
                {
                    "symbol": (row.get("symbol") or "").strip(),
                    "name": (row.get("name") or "").strip(),
                    "sector": (row.get("sector") or "").strip(),
                }
                for row in csv.DictReader(handle)
            ]
        return [row for row in rows if row["symbol"]]
    except OSError as exc:
        logger.warning("failed to read symbols catalog %s: %s", path, exc)
        return []


def _rank(row: dict[str, str], query: str) -> int:
    """Lower is better: symbol-prefix < name-prefix < substring < no-match(9)."""
    symbol = row["symbol"].upper()
    name = row["name"].upper()
    if symbol.startswith(query):
        return 0
    if name.startswith(query):
        return 1
    if query in symbol or query in name:
        return 2
    return 9


def search_symbols(query: str, limit: int = 10) -> list[dict[str, str]]:
    """Return up to ``limit`` catalog rows matching ``query`` (symbol or name)."""
    normalized = query.strip().upper()
    if not normalized:
        return []
    limit = max(1, min(limit, 50))
    ranked = sorted(
        ((rank, row) for row in _catalog() if (rank := _rank(row, normalized)) < 9),
        key=lambda pair: (pair[0], pair[1]["symbol"]),
    )
    return [row for _rank_value, row in ranked[:limit]]
