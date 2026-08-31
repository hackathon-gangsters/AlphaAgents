"""Live news headlines for watched tickers (structured, failure-tolerant).

Wraps ``yf.Ticker(symbol).get_news`` and reuses the analyst news tool's
``_extract_article_data`` parser to return structured items for the dashboard
news corner and per-ticker detail.  Any per-symbol failure degrades to ``[]`` so
one bad symbol never breaks the whole feed.
"""

from __future__ import annotations

import logging

import yfinance as yf

from agent_runtime.workflow.analyst.utils.news_tools import _extract_article_data

logger = logging.getLogger(__name__)

NEWS_LIMIT_PER_SYMBOL = 8


def latest_headlines(symbol: str, limit: int = NEWS_LIMIT_PER_SYMBOL) -> list[dict]:
    """Return recent structured headlines for one symbol (``[]`` on any error)."""
    symbol = symbol.strip().upper()
    if not symbol:
        return []
    try:
        raw = yf.Ticker(symbol).get_news(count=limit) or []
    except Exception as exc:  # noqa: BLE001 - external provider; degrade gracefully
        logger.warning("news fetch failed for %s: %s", symbol, exc)
        return []

    items: list[dict] = []
    for article in raw:
        data = _extract_article_data(article)
        pub_date = data.get("pub_date")
        items.append(
            {
                "symbol": symbol,
                "title": data.get("title", ""),
                "publisher": data.get("publisher", ""),
                "summary": data.get("summary", ""),
                "link": data.get("link", ""),
                "published_at": pub_date.isoformat() if pub_date else None,
            }
        )
    return items
