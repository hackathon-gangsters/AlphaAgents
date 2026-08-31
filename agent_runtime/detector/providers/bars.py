"""Batched daily OHLCV bars for the price-move and volume-spike detectors.

Both rules read the same pull, so one ``yf.download`` per scan serves the whole
watchlist.  Yahoo Finance is reused deliberately: the Market Analyst and the
backtest engine already source prices from it, so the detector and the analysis
a detection would trigger cannot disagree about what happened.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import pandas as pd
import yfinance as yf

from agent_runtime.config import YFINANCE_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)

SOURCE = "Yahoo Finance via yfinance"
_REQUIRED_COLUMNS = ("Close", "Volume")
# Six months of sessions comfortably covers a 20-session window plus holidays,
# and costs the same single request as a shorter window.
_DEFAULT_PERIOD = "6mo"


def _extract_symbol(downloaded: pd.DataFrame, symbol: str) -> pd.DataFrame | None:
    """Pull one symbol's frame out of a batched download.

    ``yf.download`` returns different column shapes depending on the number of
    tickers, the ``group_by`` setting and the yfinance version, so handle each
    rather than depending on one.
    """
    if downloaded is None or downloaded.empty:
        return None

    if isinstance(downloaded.columns, pd.MultiIndex):
        level_0 = set(downloaded.columns.get_level_values(0))
        if symbol in level_0:  # group_by="ticker"
            frame = downloaded[symbol]
        elif set(_REQUIRED_COLUMNS) <= level_0:  # group_by="column"
            try:
                frame = downloaded.xs(symbol, axis=1, level=1)
            except KeyError:
                return None
        else:
            return None
    else:  # single ticker, flat columns
        frame = downloaded

    if not set(_REQUIRED_COLUMNS) <= set(frame.columns):
        return None
    return frame


def _clean(frame: pd.DataFrame) -> pd.DataFrame:
    """Sort by session and drop rows with no usable price or volume."""
    cleaned = frame.dropna(subset=list(_REQUIRED_COLUMNS)).sort_index()
    return cleaned[cleaned["Close"] > 0]


def fetch_daily_bars(
    symbols: Sequence[str],
    *,
    min_sessions: int = 22,
    period: str = _DEFAULT_PERIOD,
) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
    """Fetch adjusted daily bars for every symbol in one request.

    Args:
        symbols: watchlist symbols to fetch.
        min_sessions: a symbol with fewer usable sessions is reported as an
            error rather than returned, so no rule has to re-check length.
        period: yfinance lookback window.

    Returns:
        ``(frames, errors)`` — one cleaned frame per symbol that came back
        usable, and a ``symbol -> message`` map for the rest.
    """
    wanted = [s.strip().upper() for s in symbols if s and s.strip()]
    if not wanted:
        return {}, {}

    try:
        # auto_adjust back-adjusts for splits, which matters for the volume rule:
        # an unadjusted 4:1 split looks exactly like a 4x volume spike.
        downloaded = yf.download(
            tickers=wanted,
            period=period,
            interval="1d",
            group_by="ticker",
            auto_adjust=True,
            actions=False,
            progress=False,
            threads=True,
            timeout=YFINANCE_TIMEOUT_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 - a provider outage is not a bug
        message = f"price download failed: {type(exc).__name__}: {exc}"
        logger.warning("%s (%d symbols)", message, len(wanted))
        return {}, dict.fromkeys(wanted, message)

    frames: dict[str, pd.DataFrame] = {}
    errors: dict[str, str] = {}
    for symbol in wanted:
        extracted = _extract_symbol(downloaded, symbol)
        if extracted is None:
            errors[symbol] = "no price history returned"
            continue
        cleaned = _clean(extracted)
        if len(cleaned) < min_sessions:
            errors[symbol] = (
                f"only {len(cleaned)} usable sessions; {min_sessions} required"
            )
            continue
        frames[symbol] = cleaned
    return frames, errors
