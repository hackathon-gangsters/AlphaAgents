from __future__ import annotations

import contextlib
import logging
import time
from datetime import datetime, timedelta, timezone

import yfinance as yf
from dateutil.relativedelta import relativedelta
from yfinance.exceptions import YFRateLimitError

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

# Known crypto base currencies (validated after stripping a quote suffix).
_CRYPTO_BASES = frozenset(
    {"BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "LTC", "BCH", "DOT", "AVAX", "LINK"}
)
# Quote suffixes stripped off a crypto symbol to recover its base.
_CRYPTO_QUOTES = ("USDT", "USDC", "USD")
# ISO currency codes; a 6-char symbol splitting into two of these becomes PAIR=X.
_FOREX_CURRENCIES = frozenset(
    {
        "USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD",
        "CNY", "CNH", "HKD", "SGD", "SEK", "NOK", "DKK", "PLN",
        "MXN", "ZAR", "TRY", "INR", "KRW", "BRL", "RUB", "THB",
    }
)
# Broker/ trader spellings -> Yahoo Finance ticker (highest-priority lookup).
_ALIASES = {
    "XAUUSD": "GC=F", "XAU": "GC=F", "GOLD": "GC=F",
    "XAGUSD": "SI=F", "XAG": "SI=F", "SILVER": "SI=F",
    "XPTUSD": "PL=F", "XPDUSD": "PA=F",
    "WTICOUSD": "CL=F", "USOIL": "CL=F", "WTI": "CL=F",
    "BCOUSD": "BZ=F", "UKOIL": "BZ=F", "BRENT": "BZ=F",
    "NATGAS": "NG=F", "XNGUSD": "NG=F",
    "COPPER": "HG=F", "XCUUSD": "HG=F",
    "SPX500": "^GSPC", "US500": "^GSPC", "SPX": "^GSPC",
    "NAS100": "^NDX", "US100": "^NDX", "USTEC": "^NDX",
    "US30": "^DJI", "DJI30": "^DJI", "WS30": "^DJI",
    "GER40": "^GDAXI", "GER30": "^GDAXI", "DE40": "^GDAXI",
    "UK100": "^FTSE", "JP225": "^N225", "JPN225": "^N225",
    "FRA40": "^FCHI", "EU50": "^STOXX50E", "HK50": "^HSI",
}


def crypto_base(raw: str) -> str | None:
    """Return the crypto base (e.g. ``BTC``) for a USD/USDT/USDC-quoted crypto
    symbol in any form (``BTC-USD``, ``BTCUSD``, ``BTC-USDT``), else None.
    Purely syntactic.
    """
    if not isinstance(raw, str):
        return None
    compact = raw.strip().upper().rstrip("+").replace("-", "")
    for quote in _CRYPTO_QUOTES:
        if compact.endswith(quote):
            base = compact[: -len(quote)]
            return base if base in _CRYPTO_BASES else None
    return None


def normalize_symbol(raw: str) -> str:
    """Map a user/broker symbol to its canonical Yahoo Finance symbol.

    Resolution order: alias table -> crypto rule (``BASE-USD``) -> forex rule
    (``PAIR=X``) -> passthrough upper-cased. Purely syntactic; no network.
    """
    if not isinstance(raw, str) or not raw.strip():
        return raw
    s = raw.strip().upper().rstrip("+")

    crypto = (lambda b: f"{b}-USD" if b else None)(crypto_base(s))
    if s in _ALIASES:
        canonical = _ALIASES[s]
    elif crypto is not None:
        canonical = crypto
    elif len(s) == 6 and s[:3] in _FOREX_CURRENCIES and s[3:] in _FOREX_CURRENCIES:
        canonical = f"{s}=X"
    else:
        canonical = s
    return canonical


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
    canonical = normalize_symbol(ticker)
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
