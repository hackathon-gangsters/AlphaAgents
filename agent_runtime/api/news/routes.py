"""News route.

    GET /news?symbols=AAPL,MSFT&limit=8  -- merged, recency-sorted headlines

Fetches each symbol concurrently (yfinance is blocking, so offloaded to
threads) and merges the results newest-first.  Capped at 20 symbols per call.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from agent_runtime.news import NEWS_LIMIT_PER_SYMBOL, latest_headlines

router = APIRouter(tags=["news"])

MAX_SYMBOLS_PER_CALL = 20


@router.get("/news")
async def news(symbols: str = "", limit: int = NEWS_LIMIT_PER_SYMBOL) -> list[dict]:
    """Return merged, recency-sorted headlines for the comma-separated symbols."""
    parsed = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    # De-dupe while preserving order, then cap.
    unique = list(dict.fromkeys(parsed))[:MAX_SYMBOLS_PER_CALL]
    if not unique:
        return []

    per_symbol = await asyncio.gather(
        *(asyncio.to_thread(latest_headlines, symbol, limit) for symbol in unique)
    )
    merged = [item for group in per_symbol for item in group]
    merged.sort(key=lambda item: item["published_at"] or "", reverse=True)
    return merged
