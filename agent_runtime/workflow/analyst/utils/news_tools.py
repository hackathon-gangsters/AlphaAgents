from __future__ import annotations

import contextlib
import logging
import re
from datetime import datetime, timedelta, timezone

from ddgs import DDGS

from agent_runtime.backtest.symbols import (
    YahooSymbolError,
    resolve_yahoo_symbol,
)
from agent_runtime.backtest.symbols import (
    crypto_base as _crypto_base,
)

logger = logging.getLogger(__name__)

NEWS_ARTICLE_LIMIT = 20
GLOBAL_NEWS_ARTICLE_LIMIT = 10
GLOBAL_NEWS_LOOKBACK_DAYS = 365
GLOBAL_NEWS_QUERIES = (
    "Federal Reserve interest rates inflation",
    "S&P 500 earnings GDP economic outlook",
    "geopolitical risk trade war sanctions",
    "ECB Bank of England BOJ central bank policy",
    "oil commodities supply chain energy",
)

# ddgs's news search only accepts day/week/month/year buckets (no arbitrary
# custom range), so a requested lookback gets rounded up to the smallest
# bucket that covers it. A year is the widest bucket available.
_RELATIVE_DATE_RE = re.compile(
    r"(\d+)\s*(hour|day|week|month|year)s?\s+ago", re.IGNORECASE
)
_RELATIVE_DATE_UNIT_DAYS = {
    "hour": 0,
    "day": 1,
    "week": 7,
    "month": 30,
    "year": 365,
}


def normalize_symbol(raw: str) -> str:
    """Map a user/broker symbol to its canonical Yahoo Finance symbol.

    Resolution order: alias table -> crypto rule (``BASE-USD``) -> forex rule
    (``PAIR=X``) -> passthrough upper-cased. Purely syntactic; no network.
    """
    return resolve_yahoo_symbol(raw)


def crypto_base(raw: str) -> str | None:
    """Compatibility export for sentiment tools using Yahoo's crypto syntax."""
    return _crypto_base(raw)


def _as_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC-aware; naive values are assumed UTC."""
    return (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt.astimezone(timezone.utc)
    )


def _parse_news_date(raw: str | None) -> datetime | None:
    """Parse a ddgs news timestamp: ISO-8601, or a relative 'N units ago' string."""
    if not raw:
        return None
    with contextlib.suppress(ValueError):
        return _as_utc(datetime.fromisoformat(raw.replace("Z", "+00:00")))
    match = _RELATIVE_DATE_RE.search(raw)
    if match:
        count = int(match.group(1))
        unit_days = _RELATIVE_DATE_UNIT_DAYS[match.group(2).lower()]
        hours = count if match.group(2).lower() == "hour" else 0
        return datetime.now(timezone.utc) - timedelta(
            days=count * unit_days, hours=hours
        )
    return None


def _extract_article_data(article: dict) -> dict:
    """Extract article data from a ddgs news result."""
    return {
        "title": article.get("title") or "No title",
        "summary": article.get("body", ""),
        "publisher": article.get("source") or "Unknown",
        "link": article.get("url", ""),
        "pub_date": _parse_news_date(article.get("date")),
    }


def extract_yf_article(article: dict) -> dict:
    """Parse one ``yfinance.get_news()`` item into a flat structured record.

    Modern yfinance nests fields under ``content`` (``content.title``,
    ``content.provider.displayName``, ``content.canonicalUrl.url``,
    ``content.pubDate``).  Older/flat payloads (``title``/``publisher``/``link``/
    ``providerPublishTime``) are handled as a fallback so a future shape change
    degrades gracefully instead of collapsing to "Unknown".
    """
    content = article.get("content")
    if not isinstance(content, dict):
        content = article  # flat/legacy payload

    provider = content.get("provider")
    publisher = provider.get("displayName") if isinstance(provider, dict) else None
    publisher = publisher or content.get("publisher") or ""

    link = ""
    for key in ("canonicalUrl", "clickThroughUrl"):
        ref = content.get(key)
        if isinstance(ref, dict) and ref.get("url"):
            link = ref["url"]
            break
    link = link or content.get("link") or ""

    pub_raw = content.get("pubDate") or content.get("displayTime")
    pub_date = _parse_news_date(pub_raw) if isinstance(pub_raw, str) else None
    if pub_date is None:
        epoch = content.get("providerPublishTime")
        if isinstance(epoch, int | float):
            pub_date = datetime.fromtimestamp(epoch, tz=timezone.utc)

    return {
        "title": content.get("title") or "",
        "summary": content.get("summary") or content.get("description") or "",
        "publisher": publisher,
        "link": link,
        "pub_date": pub_date,
    }


def _in_news_window(pub_date, start_dt, end_dt) -> bool:
    """Whether an article belongs in the half-open window ``[start, end + 1d)``.

    An undated article is kept only when the window reaches the present (live
    run) — in a historical/backtest window it's excluded.
    """
    end = _as_utc(end_dt)
    if pub_date is not None:
        return _as_utc(start_dt) <= _as_utc(pub_date) < end + timedelta(days=1)
    return end >= datetime.now(timezone.utc) - timedelta(days=1)


def _timelimit_for_lookback(days: int) -> str:
    """Map a lookback window (in days) to ddgs's day/week/month/year time filter."""
    if days <= 1:
        return "d"
    if days <= 7:
        return "w"
    if days <= 31:
        return "m"
    return "y"


def _fetch_news(query: str, *, timelimit: str, max_results: int) -> list[dict]:
    """Run one ddgs news search; returns ``[]`` on any failure (rate limit, network, etc.)."""
    try:
        with DDGS() as ddgs:
            return ddgs.news(query, timelimit=timelimit, max_results=max_results)
    except Exception as exc:  # noqa: BLE001 - tools must fail soft
        logger.warning("ddgs news search failed for %r: %s", query, exc)
        return []


def _nearest_within_window(
    articles: list[dict], start_dt: datetime, end_dt: datetime, limit: int
) -> list[dict]:
    """Dedupe by title and keep the ``limit`` articles nearest ``end_dt`` within the window."""
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    ordered = sorted(articles, key=lambda d: d["pub_date"] or epoch, reverse=True)
    seen_titles: set[str] = set()
    kept: list[dict] = []
    for data in ordered:
        if data["title"] in seen_titles:
            continue
        if not _in_news_window(data["pub_date"], start_dt, end_dt):
            continue
        seen_titles.add(data["title"])
        kept.append(data)
        if len(kept) >= limit:
            break
    return kept


def _format_articles(articles: list[dict]) -> str:
    parts: list[str] = []
    for data in articles:
        parts.append(f"### {data['title']} (source: {data['publisher']})\n")
        if data["summary"]:
            parts.append(f"{data['summary']}\n")
        if data["link"]:
            parts.append(f"Link: {data['link']}\n")
        parts.append("\n")
    return "".join(parts)


def get_news(
    ticker: str, start_date: str, end_date: str, limit: int = NEWS_ARTICLE_LIMIT
) -> str:
    """Retrieve the ``limit`` news articles for a ticker nearest ``end_date``.

    Searches within ``[start_date, end_date]``; coverage reaches back up to
    roughly one year, capped by the news search backend.
    """
    try:
        canonical = normalize_symbol(ticker)
    except YahooSymbolError as error:
        return f"Invalid Yahoo Finance symbol: {error}"
    resolved = "" if canonical == ticker else f" (resolved to {canonical})"

    try:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(
            tzinfo=timezone.utc
        )
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        return f"Invalid date: {exc}"

    days_back = max((datetime.now(timezone.utc) - start_dt).days, 1)
    timelimit = _timelimit_for_lookback(days_back)
    raw = _fetch_news(
        f"{canonical} stock news", timelimit=timelimit, max_results=max(limit * 3, 30)
    )
    if not raw:
        return f"No news found for {ticker}{resolved}"

    articles = [_extract_article_data(a) for a in raw]
    kept = _nearest_within_window(articles, start_dt, end_dt, limit)
    if not kept:
        return (
            f"No news found for {ticker}{resolved} between {start_date} and {end_date}"
        )
    return (
        f"## {ticker}{resolved} News, from {start_date} to {end_date}:"
        f"\n\n{_format_articles(kept)}"
    )


def get_global_news(
    curr_date: str,
    look_back_days: int | None = None,
    limit: int | None = None,
) -> str:
    """Retrieve the ``limit`` global/macro news articles nearest ``curr_date``.

    Searches a curated set of macro queries; ``look_back_days`` defaults to
    about one year.
    """
    if look_back_days is None:
        look_back_days = GLOBAL_NEWS_LOOKBACK_DAYS
    if limit is None:
        limit = GLOBAL_NEWS_ARTICLE_LIMIT

    try:
        curr_dt = datetime.strptime(curr_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        return f"Invalid date: {exc}"
    start_dt = curr_dt - timedelta(days=look_back_days)
    start_date = start_dt.strftime("%Y-%m-%d")

    timelimit = _timelimit_for_lookback(look_back_days)
    all_articles: list[dict] = []
    for query in GLOBAL_NEWS_QUERIES:
        for raw in _fetch_news(query, timelimit=timelimit, max_results=limit):
            all_articles.append(_extract_article_data(raw))

    if not all_articles:
        return f"No global news found for {curr_date}"

    kept = _nearest_within_window(all_articles, start_dt, curr_dt, limit)
    if not kept:
        return f"No global news found between {start_date} and {curr_date}"
    return (
        f"## Global Market News, from {start_date} to {curr_date}:"
        f"\n\n{_format_articles(kept)}"
    )


def search_news(
    query: str,
    curr_date: str | None = None,
    look_back_days: int = GLOBAL_NEWS_LOOKBACK_DAYS,
    limit: int = 15,
) -> str:
    """Free-form keyword/theme news search; ``look_back_days`` defaults to about one year."""
    if curr_date:
        try:
            end_dt = datetime.strptime(curr_date, "%Y-%m-%d").replace(
                tzinfo=timezone.utc
            )
        except ValueError as exc:
            return f"Invalid date: {exc}"
    else:
        end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(days=look_back_days)
    start_date = start_dt.strftime("%Y-%m-%d")
    end_date = end_dt.strftime("%Y-%m-%d")

    timelimit = _timelimit_for_lookback(look_back_days)
    raw = _fetch_news(query, timelimit=timelimit, max_results=max(limit * 3, 30))
    if not raw:
        notemp = f" for query '{query}'" if query else ""
        return f"No news found{notemp}"

    articles = [_extract_article_data(a) for a in raw]
    kept = _nearest_within_window(articles, start_dt, end_dt, limit)
    if not kept:
        return f"No news found for '{query}' between {start_date} and {end_date}"
    return f"## News search: '{query}' ({start_date} to {end_date})\n\n{_format_articles(kept)}"
