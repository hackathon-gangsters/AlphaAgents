"""Deterministic Yahoo Finance tools for the Market Analyst subagent."""

from __future__ import annotations

import time
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

import pandas as pd
import yfinance as yf

from agent_runtime.backtest.symbols import YahooSymbolError, resolve_yahoo_symbol

SOURCE = "Yahoo Finance via yfinance"
_HISTORY_CACHE_TTL_SECONDS = 300
SUPPORTED_METRICS = frozenset(
    {
        "total_return",
        "realized_volatility",
        "max_drawdown",
        "moving_averages",
        "volume_trend",
    }
)


def _error(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"status": "error", "error": {"code": code, "message": message}, **details}


def _parse_period(
    start_date: str | None, end_date: str | None
) -> tuple[str, str] | dict[str, Any]:
    """Resolve optional ISO dates to the documented trailing-year default."""
    today = date.today()
    start = start_date or (today - timedelta(days=365)).isoformat()
    end = end_date or today.isoformat()
    try:
        parsed_start = date.fromisoformat(start)
        parsed_end = date.fromisoformat(end)
    except ValueError:
        return _error(
            "invalid_date",
            "start_date and end_date must use YYYY-MM-DD format.",
        )
    if parsed_start >= parsed_end:
        return _error("invalid_date_range", "start_date must be earlier than end_date.")
    return parsed_start.isoformat(), parsed_end.isoformat()


def _normalise_symbol(symbol: str) -> str | dict[str, Any]:
    if not isinstance(symbol, str) or not symbol.strip():
        return _error(
            "symbol_required",
            "Provide an explicit Yahoo Finance symbol; company-name guessing is not supported.",
        )
    try:
        return resolve_yahoo_symbol(symbol)
    except YahooSymbolError as error:
        return _error("invalid_symbol", str(error))


@lru_cache(maxsize=32)
def _load_history(
    symbol: str, start_date: str, end_date: str, cache_bucket: int
) -> pd.DataFrame:
    """Load adjusted daily history, cached per symbol/date range/time bucket.

    ``cache_bucket`` is unused in the body; it only scopes the memo so the cache
    self-invalidates every ``_HISTORY_CACHE_TTL_SECONDS`` instead of serving
    day-stale data.
    """
    history = yf.Ticker(symbol).history(
        start=start_date,
        end=end_date,
        auto_adjust=True,
        actions=False,
    )
    if history.empty:
        raise ValueError(
            "Yahoo Finance returned no price history for this symbol and period."
        )
    return history.copy()


def get_live_quote(symbol: str) -> dict[str, float | None] | None:
    """Fetch the latest intraday price and prior close via yfinance ``fast_info``.

    Returns the live ``last_price``, ``previous_close``, and the day-change
    percent (live price vs prior close). Returns ``None`` when the quote is
    unavailable (off-hours, delisted, network), so callers can fall back to the
    daily-history close.
    """
    resolved_symbol = _normalise_symbol(symbol)
    if isinstance(resolved_symbol, dict):
        return None
    try:
        fast_info = yf.Ticker(resolved_symbol).fast_info
        last_price = getattr(fast_info, "last_price", None)
        previous_close = getattr(fast_info, "previous_close", None)
    except Exception:  # fast_info failures fall back to daily-history close.
        return None
    if last_price is None or pd.isna(last_price):
        return None
    daily_change_pct = (
        (last_price / previous_close - 1) * 100
        if previous_close and not pd.isna(previous_close)
        else None
    )
    return {
        "last_price": _round(last_price),
        "previous_close": _round(previous_close),
        "daily_change_pct": _round(daily_change_pct),
    }


def _get_history(
    symbol: str, start_date: str, end_date: str
) -> tuple[pd.DataFrame | None, dict[str, Any] | None]:
    cache_bucket = int(time.time() // _HISTORY_CACHE_TTL_SECONDS)
    try:
        history = _load_history(symbol, start_date, end_date, cache_bucket)
    except Exception as exc:  # yfinance failures must remain visible to the agent.
        return None, _error("market_data_unavailable", str(exc))
    if "Close" not in history.columns:
        return None, _error(
            "missing_price_data", "Yahoo history did not include a Close column."
        )

    cleaned = history.copy()
    cleaned["Close"] = pd.to_numeric(cleaned["Close"], errors="coerce")
    cleaned = cleaned.dropna(subset=["Close"])
    if cleaned.empty:
        return None, _error(
            "missing_price_data", "Yahoo history contains no usable close prices."
        )
    return cleaned, None


def _round(value: float | int | None, digits: int = 2) -> float | None:
    return None if value is None or pd.isna(value) else round(float(value), digits)


def _as_of(history: pd.DataFrame) -> str:
    return pd.Timestamp(history.index[-1]).date().isoformat()


def get_market_snapshot(symbol: str) -> dict[str, Any]:
    """Get current/end-of-period price, volume, and 52-week context for one Yahoo symbol."""
    resolved_symbol = _normalise_symbol(symbol)
    if isinstance(resolved_symbol, dict):
        return resolved_symbol

    period = _parse_period(None, None)
    assert not isinstance(period, dict)
    start_date, end_date = period
    history, error = _get_history(resolved_symbol, start_date, end_date)
    if error:
        return error
    assert history is not None

    close = history["Close"]
    volume = (
        pd.to_numeric(history["Volume"], errors="coerce")
        if "Volume" in history.columns
        else None
    )
    latest_close = close.iloc[-1]
    previous_close = close.iloc[-2] if len(close) > 1 else None
    daily_change_pct = (
        (latest_close / previous_close - 1) * 100 if previous_close else None
    )
    latest_volume = volume.iloc[-1] if volume is not None else None
    avg_volume = volume.tail(20).mean() if volume is not None else None

    # Prefer the live intraday quote for price/day-change; fall back to the daily
    # bar when fast_info is unavailable (off-hours, delisted, network).
    snapshot_close = _round(latest_close)
    snapshot_daily_change_pct = _round(daily_change_pct)
    live_quote = get_live_quote(resolved_symbol)
    if live_quote is not None:
        if live_quote.get("last_price") is not None:
            snapshot_close = live_quote["last_price"]
        if live_quote.get("daily_change_pct") is not None:
            snapshot_daily_change_pct = live_quote["daily_change_pct"]

    return {
        "status": "ok",
        "symbol": resolved_symbol,
        "source": SOURCE,
        "as_of": _as_of(history),
        "observation_count": len(history),
        "snapshot": {
            "close": snapshot_close,
            "daily_change_pct": snapshot_daily_change_pct,
            "volume": _round(latest_volume, 0),
            "average_volume_20d": _round(avg_volume, 0),
            "high_52w": _round(close.max()),
            "low_52w": _round(close.min()),
        },
    }


def calculate_market_metrics(
    symbol: str,
    metrics: list[str],
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Calculate selected price/volume metrics from adjusted Yahoo daily history.

    Supported metrics: total_return, realized_volatility, max_drawdown,
    moving_averages, and volume_trend. Dates default to the trailing year.
    """
    resolved_symbol = _normalise_symbol(symbol)
    if isinstance(resolved_symbol, dict):
        return resolved_symbol
    if not isinstance(metrics, list) or not metrics:
        return _error("metrics_required", "Provide at least one supported metric.")
    unsupported = sorted(set(metrics) - SUPPORTED_METRICS)
    if unsupported:
        return _error(
            "unsupported_metric",
            "Requested metrics are not supported.",
            unsupported_metrics=unsupported,
            supported_metrics=sorted(SUPPORTED_METRICS),
        )

    period = _parse_period(start_date, end_date)
    if isinstance(period, dict):
        return period
    resolved_start, resolved_end = period
    history, error = _get_history(resolved_symbol, resolved_start, resolved_end)
    if error:
        return error
    assert history is not None

    close = history["Close"]
    daily_returns = close.pct_change().dropna()
    results: dict[str, Any] = {}
    unavailable: dict[str, str] = {}

    if "total_return" in metrics:
        if len(close) < 2:
            unavailable["total_return"] = "At least two closing prices are required."
        else:
            results["total_return"] = {
                "pct": _round((close.iloc[-1] / close.iloc[0] - 1) * 100)
            }

    if "realized_volatility" in metrics:
        if len(daily_returns) < 2:
            unavailable["realized_volatility"] = (
                "At least three closing prices are required."
            )
        else:
            results["realized_volatility"] = {
                "annualized_pct": _round(daily_returns.std(ddof=1) * (252**0.5) * 100)
            }

    if "max_drawdown" in metrics:
        if len(close) < 2:
            unavailable["max_drawdown"] = "At least two closing prices are required."
        else:
            drawdown = close.div(close.cummax()).sub(1)
            trough_index = drawdown.idxmin()
            peak_index = close.loc[:trough_index].idxmax()
            results["max_drawdown"] = {
                "pct": _round(drawdown.min() * 100),
                "peak_date": pd.Timestamp(peak_index).date().isoformat(),
                "trough_date": pd.Timestamp(trough_index).date().isoformat(),
            }

    if "moving_averages" in metrics:
        averages: dict[str, Any] = {}
        for window in (20, 50, 200):
            key = f"ma_{window}"
            if len(close) < window:
                averages[key] = None
            else:
                average = close.rolling(window).mean().iloc[-1]
                averages[key] = {
                    "value": _round(average),
                    "price_vs_average_pct": _round(
                        (close.iloc[-1] / average - 1) * 100
                    ),
                }
        results["moving_averages"] = averages

    if "volume_trend" in metrics:
        if "Volume" not in history.columns:
            unavailable["volume_trend"] = (
                "Yahoo history did not include a Volume column."
            )
        else:
            volume = pd.to_numeric(history["Volume"], errors="coerce").dropna()
            if len(volume) < 2:
                unavailable["volume_trend"] = (
                    "At least two volume observations are required."
                )
            else:
                recent = volume.tail(20).mean()
                previous = volume.iloc[-40:-20].mean() if len(volume) >= 40 else None
                results["volume_trend"] = {
                    "latest_volume": _round(volume.iloc[-1], 0),
                    "average_volume_20d": _round(recent, 0),
                    "previous_average_volume_20d": _round(previous, 0),
                    "average_volume_change_pct": _round(
                        (recent / previous - 1) * 100 if previous else None
                    ),
                }

    status = "ok" if not unavailable else "partial" if results else "error"
    return {
        "status": status,
        "symbol": resolved_symbol,
        "source": SOURCE,
        "requested_period": {"start_date": resolved_start, "end_date": resolved_end},
        "actual_period": {
            "start_date": pd.Timestamp(history.index[0]).date().isoformat(),
            "end_date": _as_of(history),
        },
        "observation_count": len(history),
        "metrics": results,
        "unavailable_metrics": unavailable,
    }
