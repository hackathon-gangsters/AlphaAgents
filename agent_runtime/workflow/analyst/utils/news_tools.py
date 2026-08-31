from __future__ import annotations

import contextlib
import logging
import time
from datetime import datetime, timedelta, timezone

import yfinance as yf
from dateutil.relativedelta import relativedelta
from yfinance.exceptions import YFRateLimitError

from agent_runtime.backtest.symbols import (
    YahooSymbolError,
    crypto_base as _crypto_base,
    resolve_yahoo_symbol,
)

logger = logging.getLogger(__name__)

NEWS_ARTICLE_LIMIT = 20
GLOBAL_NEWS_ARTICLE_LIMIT = 10
GLOBAL_NEWS_LOOKBACK_DAYS = 7
GLOBAL_NEWS_QUERIES = (
    "Federal Reserve interest rates inflation",
    "S&P 500 earnings GDP economic outlook",
    "geopolitical risk trade war sanctions",
    "ECB Bank of England BOJ central bank policy",
    "oil commodities supply chain energy",
)


def normalize_symbol(raw: str) -> str:
    """Map a user/broker symbol to its canonical Yahoo Finance symbol.

    Resolution order: alias table -> crypto rule (``BASE-USD``) -> forex rule
    (``PAIR=X``) -> passthrough upper-cased. Purely syntactic; no network.
    """
    return resolve_yahoo_symbol(raw)


def crypto_base(raw: str) -> str | None:
    """Compatibility export for sentiment tools using Yahoo's crypto syntax."""
    return _crypto_base(raw)


def yf_retry(func, max_retries: int = 3, base_delay: float = 2.0):
    """Execute a yfinance call with exponential backoff on rate limits."""
    for attempt in range(max_retries + 1):
        try:
            return func()
        except YFRateLimitError:
            if attempt < max_retries:
                delay = base_delay * (2 ** attempt)
                logger.warning(
                    "Yahoo Finance rate limited, retrying in %.0fs (attempt %d/%d)",
                    delay, attempt + 1, max_retries,
                )
                time.sleep(delay)
            else:
                raise


def _as_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC-aware; naive values are assumed UTC."""
    return (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt.astimezone(timezone.utc)
    )


def _extract_article_data(article: dict) -> dict:
    """Extract article data from yfinance news format (handles nested and flat)."""
    if "content" in article:
        content = article["content"]
        title = content.get("title", "No title")
        summary = content.get("summary", "")
        provider = content.get("provider", {})
        publisher = provider.get("displayName", "Unknown")
        url_obj = content.get("canonicalUrl") or content.get("clickThroughUrl") or {}
        link = url_obj.get("url", "")
        pub_date_str = content.get("pubDate", "")
        pub_date = None
        if pub_date_str:
            with contextlib.suppress(ValueError, AttributeError):
                pub_date = datetime.fromisoformat(pub_date_str.replace("Z", "+00:00"))
        return {
            "title": title,
            "summary": summary,
            "publisher": publisher,
            "link": link,
            "pub_date": pub_date,
        }

    pub_date = None
    ts = article.get("providerPublishTime")
    if ts:
        with contextlib.suppress(ValueError, OSError, TypeError):
            pub_date = datetime.fromtimestamp(ts, tz=timezone.utc)
    return {
        "title": article.get("title", "No title"),
        "summary": article.get("summary", ""),
        "publisher": article.get("publisher", "Unknown"),
        "link": article.get("link", ""),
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


def get_news(ticker: str, start_date: str, end_date: str) -> str:
    """Retrieve news for a specific ticker within a date window via yfinance."""
    try:
        canonical = normalize_symbol(ticker)
    except YahooSymbolError as error:
        return f"Invalid Yahoo Finance symbol: {error}"
    resolved = "" if canonical == ticker else f" (resolved to {canonical})"
    try:
        stock = yf.Ticker(canonical)
        news = yf_retry(lambda: stock.get_news(count=NEWS_ARTICLE_LIMIT))

        if not news:
            return f"No news found for {ticker}{resolved}"

        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")

        news_str = ""
        filtered_count = 0
        for article in news:
            data = _extract_article_data(article)
            if not _in_news_window(data["pub_date"], start_dt, end_dt):
                continue
            news_str += f"### {data['title']} (source: {data['publisher']})\n"
            if data["summary"]:
                news_str += f"{data['summary']}\n"
            if data["link"]:
                news_str += f"Link: {data['link']}\n"
            news_str += "\n"
            filtered_count += 1

        if filtered_count == 0:
            return (
                f"No news found for {ticker}{resolved} between "
                f"{start_date} and {end_date}"
            )
        return (
            f"## {ticker}{resolved} News, from {start_date} to {end_date}:"
            f"\n\n{news_str}"
        )
    except Exception as e:
        return f"Error fetching news for {ticker}: {e}"


def get_global_news(
    curr_date: str,
    look_back_days: int | None = None,
    limit: int | None = None,
) -> str:
    """Retrieve global/macro economic news via ``yf.Search`` across curated queries."""
    if look_back_days is None:
        look_back_days = GLOBAL_NEWS_LOOKBACK_DAYS
    if limit is None:
        limit = GLOBAL_NEWS_ARTICLE_LIMIT

    all_news: list[dict] = []
    seen_titles: set[str] = set()

    try:
        for query in GLOBAL_NEWS_QUERIES:
            search = yf_retry(
                lambda q=query: yf.Search(
                    query=q,
                    news_count=limit,
                    enable_fuzzy_query=True,
                )
            )
            if search.news:
                for article in search.news:
                    if "content" in article:
                        data = _extract_article_data(article)
                        title = data["title"]
                    else:
                        title = article.get("title", "")
                    if title and title not in seen_titles:
                        seen_titles.add(title)
                        all_news.append(article)
            if len(all_news) >= limit:
                break

        if not all_news:
            return f"No global news found for {curr_date}"

        curr_dt = datetime.strptime(curr_date, "%Y-%m-%d")
        start_dt = curr_dt - relativedelta(days=look_back_days)
        start_date = start_dt.strftime("%Y-%m-%d")

        news_str = ""
        kept = 0
        for article in all_news[:limit]:
            data = _extract_article_data(article)
            if not _in_news_window(data["pub_date"], start_dt, curr_dt):
                continue
            news_str += f"### {data['title']} (source: {data['publisher']})\n"
            if data["summary"]:
                news_str += f"{data['summary']}\n"
            if data["link"]:
                news_str += f"Link: {data['link']}\n"
            news_str += "\n"
            kept += 1

        if kept == 0:
            return f"No global news found between {start_date} and {curr_date}"
        return (
            f"## Global Market News, from {start_date} to {curr_date}:"
            f"\n\n{news_str}"
        )
    except Exception as e:
        return f"Error fetching global news: {e}"


def search_news(
    query: str,
    curr_date: str | None = None,
    look_back_days: int = 7,
    limit: int = 15,
) -> str:
    """Free-form keyword/theme news search via ``yf.Search``."""
    try:
        search = yf_retry(
            lambda: yf.Search(
                query=query,
                news_count=limit,
                enable_fuzzy_query=True,
            )
        )
        articles = search.news if search and search.news else []
        if not articles:
            notemp = f" for query '{query}'" if query else ""
            return f"No news found{notemp}"

        if curr_date:
            end_dt = datetime.strptime(curr_date, "%Y-%m-%d")
        else:
            end_dt = datetime.now()
        start_dt = end_dt - relativedelta(days=look_back_days)
        start_date = start_dt.strftime("%Y-%m-%d")
        end_date = end_dt.strftime("%Y-%m-%d")

        seen: set[str] = set()
        news_str = ""
        kept = 0
        for article in articles:
            data = _extract_article_data(article)
            title = data["title"]
            if title and title in seen:
                continue
            seen.add(title)
            if not _in_news_window(data["pub_date"], start_dt, end_dt):
                continue
            news_str += f"### {title} (source: {data['publisher']})\n"
            if data["summary"]:
                news_str += f"{data['summary']}\n"
            if data["link"]:
                news_str += f"Link: {data['link']}\n"
            news_str += "\n"
            kept += 1
            if kept >= limit:
                break

        if kept == 0:
            return f"No news found for '{query}' between {start_date} and {end_date}"
        return f"## News search: '{query}' ({start_date} to {end_date})\n\n{news_str}"
    except Exception as e:
        return f"Error searching news for '{query}': {e}"
