"""Retail/social sentiment tools for the Sentiment Analyst."""

from __future__ import annotations

import html
import http.client
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from datetime import datetime
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from agent_runtime.workflow.analyst.utils.news_tools import crypto_base

logger = logging.getLogger(__name__)


_STOCKTWITS_API = "https://api.stocktwits.com/api/2/streams/symbol/{ticker}.json"
_USER_AGENT = "alphaagents/0.1 (+https://github.com/hackathon-gangsters/AlphaAgents)"


def _stocktwits_symbol(ticker: str) -> str:
    """Map a crypto pair to StockTwits' ``<BASE>.X`` convention."""
    base = crypto_base(ticker)
    return f"{base}.X" if base else ticker.strip().upper()


def _fetch_stocktwits_raw(
    ticker: str,
    limit: int = 30,
    timeout: float = 10.0,
) -> tuple[list[dict], str | None]:
    """Fetch the raw StockTwits message list and per-message sentiment.

    Returns ``(messages, error_sentinel)``.
    """
    url = _STOCKTWITS_API.format(ticker=_stocktwits_symbol(ticker))
    req = Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
        logger.warning("StockTwits fetch failed for %s: %s", ticker, exc)
        return [], f"<stocktwits unavailable: {type(exc).__name__}>"

    messages = data.get("messages", []) if isinstance(data, dict) else []
    return messages[:limit], None


def _stocktwits_message_sentiment(m: dict) -> str | None:
    """Extract the user-labeled sentiment ("Bullish"/"Bearish") or None."""
    entities = m.get("entities") or {}
    sentiment_obj = entities.get("sentiment") or {}
    return sentiment_obj.get("basic") if isinstance(sentiment_obj, dict) else None


def get_stocktwits_messages(
    ticker: str,
    limit: int = 30,
    timeout: float = 10.0,
) -> str:
    """Fetch recent StockTwits messages for ``ticker``."""
    messages, error = _fetch_stocktwits_raw(ticker, limit=limit, timeout=timeout)
    if error is not None:
        return error
    if not messages:
        return f"<no StockTwits messages found for ${ticker.upper()}>"

    lines: list[str] = []
    bullish = bearish = unlabeled = 0
    for m in messages:
        created = m.get("created_at", "")
        user = (m.get("user") or {}).get("username", "?")
        body = (m.get("body") or "").replace("\n", " ").strip()
        if len(body) > 280:
            body = body[:280] + "…"

        sentiment = _stocktwits_message_sentiment(m)
        if sentiment == "Bullish":
            bullish += 1
            tag = "Bullish"
        elif sentiment == "Bearish":
            bearish += 1
            tag = "Bearish"
        else:
            unlabeled += 1
            tag = "no-label"
        lines.append(f"[{created} · @{user} · {tag}] {body}")

    total = bullish + bearish + unlabeled
    bull_pct = round(100 * bullish / total) if total else 0
    bear_pct = round(100 * bearish / total) if total else 0
    summary = (
        f"Bullish: {bullish} ({bull_pct}%) · "
        f"Bearish: {bearish} ({bear_pct}%) · "
        f"Unlabeled: {unlabeled} · "
        f"Total: {total} most-recent messages"
    )
    return summary + "\n\n" + "\n".join(lines)


def _compute_stocktwits_metrics(messages: list[dict]) -> dict:
    """Compute polarity / disagreement / labeled_ratio / trend from raw messages."""
    if not messages:
        return {
            "message_count": 0,
            "bullish": 0,
            "bearish": 0,
            "unlabeled": 0,
            "polarity": None,
            "labeled_ratio": None,
            "disagreement": None,
            "sentiment_trend": None,
        }

    bullish = sum(1 for m in messages if _stocktwits_message_sentiment(m) == "Bullish")
    bearish = sum(1 for m in messages if _stocktwits_message_sentiment(m) == "Bearish")
    labeled = bullish + bearish
    total = len(messages)

    polarity = (bullish - bearish) / labeled if labeled else None
    labeled_ratio = labeled / total if total else None
    disagreement = 1 - abs(bullish - bearish) / labeled if labeled else None

    def _polarity_of(subset: list[dict]) -> float | None:
        b = sum(1 for m in subset if _stocktwits_message_sentiment(m) == "Bullish")
        br = sum(1 for m in subset if _stocktwits_message_sentiment(m) == "Bearish")
        lab = b + br
        return (b - br) / lab if lab else None

    midpoint = total // 2
    if midpoint == 0 or labeled == 0:
        sentiment_trend = "insufficient"
    else:
        older_p = _polarity_of(messages[:midpoint])
        newer_p = _polarity_of(messages[midpoint:])
        if older_p is None or newer_p is None:
            sentiment_trend = "insufficient"
        else:
            delta = newer_p - older_p
            if delta > 0.1:
                sentiment_trend = "improving"
            elif delta < -0.1:
                sentiment_trend = "deteriorating"
            else:
                sentiment_trend = "flat"

    return {
        "message_count": total,
        "bullish": bullish,
        "bearish": bearish,
        "unlabeled": total - labeled,
        "polarity": round(polarity, 4) if polarity is not None else None,
        "labeled_ratio": round(labeled_ratio, 4) if labeled_ratio is not None else None,
        "disagreement": round(disagreement, 4) if disagreement is not None else None,
        "sentiment_trend": sentiment_trend,
    }


def get_sentiment_metrics(
    ticker: str,
    stocktwits_limit: int = 30,
    reddit_limit_per_sub: int = 5,
    timeout: float = 10.0,
    inter_request_delay: float = 1.0,
) -> dict:
    """Pull StockTwits + Reddit signal for ``ticker`` and compute deterministic metrics."""
    messages, st_error = _fetch_stocktwits_raw(ticker, limit=stocktwits_limit, timeout=timeout)
    st_metrics = _compute_stocktwits_metrics(messages)
    st_metrics["availability"] = (
        "ok"
        if st_error is None and messages
        else st_error or f"<no StockTwits messages found for ${ticker.upper()}>"
    )

    reddit_per_sub: dict[str, int] = {}
    reddit_total = 0
    reddit_error = None
    try:
        for i, sub in enumerate(DEFAULT_SUBREDDITS):
            if i > 0:
                time.sleep(inter_request_delay)
            posts = _fetch_subreddit_rss(ticker, sub, reddit_limit_per_sub, timeout)
            reddit_per_sub[sub] = len(posts)
            reddit_total += len(posts)
    except Exception as exc:
        reddit_error = f"<reddit unavailable: {type(exc).__name__}>"
    reddit_block = {
        "post_volume": reddit_total,
        "per_subreddit": reddit_per_sub,
        "availability": "ok" if reddit_error is None else reddit_error,
    }

    st_has_data = st_error is None and bool(messages)
    reddit_has_data = reddit_total > 0
    if st_has_data and reddit_has_data:
        status = "ok"
    elif st_has_data or reddit_has_data:
        status = "degraded"
    else:
        status = "no_data"

    return {
        "status": status,
        "stocktwits": st_metrics,
        "reddit": reddit_block,
        "mention_volume": st_metrics["message_count"] + reddit_total,
    }


_REDDIT_RSS = "https://www.reddit.com/r/{sub}/search.rss?{qs}"
_ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}

DEFAULT_SUBREDDITS = ("wallstreetbets", "stocks", "investing")


def _search_qs(ticker: str, limit: int) -> str:
    return urlencode({
        "q": ticker,
        "restrict_sr": "on",
        "sort": "new",
        "t": "week",
        "limit": limit,
    })


def _iso_to_timestamp(iso_str: str | None) -> float | None:
    if not iso_str:
        return None
    try:
        normalized = iso_str[:-1] + "+00:00" if iso_str.endswith("Z") else iso_str
        return datetime.fromisoformat(normalized).timestamp()
    except (ValueError, TypeError):
        return None


def _strip_html(content: str) -> str:
    if not content:
        return ""
    if "<!-- SC_OFF -->" in content and "<!-- SC_ON -->" in content:
        content = content.split("<!-- SC_OFF -->")[1].split("<!-- SC_ON -->")[0]
    text = re.sub(r"<[^>]+>", " ", content)
    return " ".join(html.unescape(text).split())


def _retry_after_seconds(exc: HTTPError) -> float | None:
    try:
        val = exc.headers.get("Retry-After") if getattr(exc, "headers", None) else None
        return min(float(val), 30.0) if val else None
    except (ValueError, TypeError, AttributeError):
        return None


def _fetch_subreddit_rss(
    ticker: str,
    sub: str,
    limit: int,
    timeout: float,
    _retry: bool = True,
) -> list[dict]:
    """Parse the public Atom search feed for a subreddit."""
    url = _REDDIT_RSS.format(sub=sub, qs=_search_qs(ticker, limit))
    req = Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urlopen(req, timeout=timeout) as resp:
            root = ET.fromstring(resp.read())
    except HTTPError as exc:
        if exc.code == 429 and _retry:
            wait = _retry_after_seconds(exc) or 5.0
            logger.warning(
                "Reddit RSS 429 for r/%s · %s — backing off %.1fs then retrying once",
                sub, ticker, wait,
            )
            time.sleep(wait)
            return _fetch_subreddit_rss(ticker, sub, limit, timeout, _retry=False)
        logger.warning("Reddit RSS fetch failed for r/%s · %s: %s", sub, ticker, exc)
        return []
    except (OSError, http.client.HTTPException, ET.ParseError) as exc:
        logger.warning("Reddit RSS fetch failed for r/%s · %s: %s", sub, ticker, exc)
        return []

    posts = []
    for entry in root.findall("atom:entry", _ATOM_NS)[:limit]:
        title_el = entry.find("atom:title", _ATOM_NS)
        published_el = entry.find("atom:published", _ATOM_NS)
        content_el = entry.find("atom:content", _ATOM_NS)
        posts.append({
            "title": (title_el.text if title_el is not None else "") or "",
            "score": None,
            "num_comments": None,
            "created_utc": _iso_to_timestamp(
                published_el.text if published_el is not None else None
            ),
            "selftext": _strip_html(content_el.text if content_el is not None else ""),
            "source": "rss",
        })
    return posts


def get_reddit_posts(
    query: str,
    subreddits: Iterable[str] = DEFAULT_SUBREDDITS,
    limit_per_sub: int = 5,
    timeout: float = 10.0,
    inter_request_delay: float = 1.0,
    query_type: str = "ticker",
) -> str:
    """Fetch recent Reddit posts mentioning ``query`` across finance subreddits."""
    subs = tuple(subreddits)
    if query_type == "theme":
        search_query = query.strip()
        label = query.strip()
    else:
        base = crypto_base(query)
        search_query = base if base else query.strip()
        label = search_query.upper()

    blocks: list[str] = []
    total_posts = 0
    for i, sub in enumerate(subs):
        if i > 0:
            time.sleep(inter_request_delay)
        posts = _fetch_subreddit_rss(search_query, sub, limit_per_sub, timeout)
        total_posts += len(posts)
        if not posts:
            blocks.append(
                f"r/{sub}: <no posts found mentioning {label} "
                f"in the past 7 days>"
            )
            continue

        via_rss = any(p.get("source") == "rss" for p in posts)
        header = f"r/{sub} — {len(posts)} recent posts mentioning {label}"
        header += " (via RSS feed; scores/comments unavailable):" if via_rss else ":"
        lines = [header]
        for p in posts:
            title = (p.get("title") or "").replace("\n", " ").strip()
            score = p.get("score")
            comments = p.get("num_comments")
            created = p.get("created_utc")
            created_str = (
                time.strftime("%Y-%m-%d", time.gmtime(created)) if created else "?"
            )
            meta = created_str
            if score is not None and comments is not None:
                meta += f" · {score:>4}↑ · {comments:>3}c"
            selftext = (p.get("selftext") or "").replace("\n", " ").strip()
            if len(selftext) > 240:
                selftext = selftext[:240] + "…"
            lines.append(
                f"  [{meta}] {title}"
                + (f"\n    body excerpt: {selftext}" if selftext else "")
            )
        blocks.append("\n".join(lines))

    if total_posts == 0:
        return (
            f"<no Reddit posts found mentioning {label} across "
            f"{', '.join(f'r/{s}' for s in subs)} in the past 7 days>"
        )
    return "\n\n".join(blocks)
