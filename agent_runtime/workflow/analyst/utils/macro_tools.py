"""FRED-backed macro/economic tools for the Macro Analyst subagent."""

from __future__ import annotations

import http.client
import json
import logging
import os
from datetime import date, timedelta
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

SOURCE = "FRED (Federal Reserve Economic Data) API"
_FRED_API_BASE = "https://api.stlouisfed.org/fred"
_USER_AGENT = "alphaagents/0.1 (+https://github.com/hackathon-gangsters/AlphaAgents)"
_DEFAULT_LOOKBACK_DAYS = 730  # 2 years: covers CPI YoY (13mo)

# Friendly aliases -> canonical FRED series IDs.
SERIES_ALIASES: dict[str, str] = {
    "cpi": "CPIAUCSL",
    "core_cpi": "CPILFESL",
    "pce": "PCEPI",
    "core_pce": "PCEPILFE",
    "unemployment": "UNRATE",
    "unemployment_rate": "UNRATE",
    "fed_funds": "FEDFUNDS",
    "fed_funds_rate": "FEDFUNDS",
    "treasury_3m": "DGS3MO",
    "treasury_2y": "DGS2",
    "treasury_10y": "DGS10",
    "treasury_30y": "DGS30",
    "gdp": "GDP",
    "real_gdp": "GDPC1",
    "credit_spread_hy": "BAMLH0A0HYM2",
    "credit_spread_ig": "BAMLC0A0CM",
    "credit_spread_baa10y": "BAA10Y",
}

SUPPORTED_DERIVED_METRICS = frozenset(
    {
        "yield_curve",
        "inflation_change",
        "rate_change",
        "credit_spread_change",
        "growth_trend",
    }
)


def _error(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"status": "error", "error": {"code": code, "message": message}, **details}


def _resolve_series_id(series_id: str) -> str:
    if not isinstance(series_id, str) or not series_id.strip():
        return series_id
    key = series_id.strip().lower().replace(" ", "_").replace("-", "_")
    return SERIES_ALIASES.get(key, series_id.strip())


def _safe_float(value: Any, digits: int = 6) -> float | None:
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _parse_period(
    start_date: str | None, end_date: str | None
) -> tuple[str, str] | dict[str, Any]:
    """Resolve optional ISO dates to the documented trailing-two-year default."""
    today = date.today()
    start = start_date or (today - timedelta(days=_DEFAULT_LOOKBACK_DAYS)).isoformat()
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


def _fred_get(
    path: str, params: dict[str, Any], timeout: float = 10.0
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Call one FRED endpoint. Returns ``(payload, error_sentinel)``."""
    api_key = os.getenv("FRED_API_KEY", "").strip()
    if not api_key:
        return None, _error(
            "missing_api_key", "FRED_API_KEY is not set in the environment."
        )

    query = {**params, "api_key": api_key, "file_type": "json"}
    url = f"{_FRED_API_BASE}/{path}?{urlencode(query)}"
    req = Request(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read())
    except HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="ignore")
        except Exception:  # noqa: BLE001
            pass
        return None, _error(
            "fred_http_error", f"FRED API returned HTTP {exc.code}: {detail or exc.reason}"
        )
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
        return None, _error(
            "fred_request_failed", f"FRED API request failed: {type(exc).__name__}: {exc}"
        )

    if isinstance(payload, dict) and payload.get("error_message"):
        return None, _error("fred_api_error", str(payload["error_message"]))
    return payload, None


def _fetch_series_values(
    series_id: str, start_date: str, end_date: str
) -> tuple[list[tuple[str, float]] | None, dict[str, Any] | None]:
    """Fetch ``(date, value)`` pairs for one series, oldest first, missing values dropped."""
    payload, err = _fred_get(
        "series/observations",
        {"series_id": series_id, "observation_start": start_date, "observation_end": end_date},
    )
    if err:
        return None, err
    raw = payload.get("observations") or [] if payload else []
    values = [(o["date"], _safe_float(o.get("value"))) for o in raw]
    values = [(d, v) for d, v in values if v is not None]
    if not values:
        return None, _error(
            "no_data", f"No usable observations for series '{series_id}' in the requested window."
        )
    return values, None


# ── Public tools ─────────────────────────────────────────────────────────────


def get_economic_series(
    series_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Fetch a FRED economic time series (CPI, unemployment, Fed Funds, Treasury yields, GDP, credit spreads, etc.).

    Args:
        series_id: FRED series ID (e.g. "DGS10") or alias (e.g. "cpi", "fed_funds",
            "treasury_10y"). Use search_macro_series if unknown.
        start_date: ISO date, default 2 years back.
        end_date: ISO date, default today.
    """
    resolved_id = _resolve_series_id(series_id)
    period = _parse_period(start_date, end_date)
    if isinstance(period, dict):
        return period
    obs_start, obs_end = period

    info_payload, err = _fred_get("series", {"series_id": resolved_id})
    if err:
        return err
    series_list = (info_payload.get("seriess") or []) if info_payload else []
    if not series_list:
        return _error(
            "series_not_found",
            f"No FRED series found for '{series_id}' (resolved to '{resolved_id}').",
        )
    meta = series_list[0]

    obs_payload, err = _fred_get(
        "series/observations",
        {"series_id": resolved_id, "observation_start": obs_start, "observation_end": obs_end},
    )
    if err:
        return err
    raw_obs = (obs_payload.get("observations") or []) if obs_payload else []
    observations = [{"date": o["date"], "value": _safe_float(o.get("value"))} for o in raw_obs]
    observed_count = sum(1 for o in observations if o["value"] is not None)

    return {
        "status": "ok" if observed_count else "no_data",
        "series_id": resolved_id,
        "requested_series_id": series_id,
        "title": meta.get("title"),
        "units": meta.get("units"),
        "frequency": meta.get("frequency"),
        "seasonal_adjustment": meta.get("seasonal_adjustment"),
        "last_updated": meta.get("last_updated"),
        "source": SOURCE,
        "period": {"start_date": obs_start, "end_date": obs_end},
        "observation_count": observed_count,
        "observations": observations,
    }


def search_macro_series(query: str, limit: int = 10) -> dict[str, Any]:
    """Search FRED for a series when no built-in alias fits the question.

    Args:
        query: Free-text search (e.g. "housing starts").
        limit: Max results, default 10.
    """
    if not isinstance(query, str) or not query.strip():
        return _error("query_required", "Provide a non-empty search query.")

    payload, err = _fred_get(
        "series/search",
        {
            "search_text": query.strip(),
            "limit": limit,
            "order_by": "popularity",
            "sort_order": "desc",
        },
    )
    if err:
        return err
    results = (payload.get("seriess") or []) if payload else []
    if not results:
        return {"status": "no_data", "query": query, "source": SOURCE, "results": []}

    return {
        "status": "ok",
        "query": query,
        "source": SOURCE,
        "results": [
            {
                "series_id": r.get("id"),
                "title": r.get("title"),
                "frequency": r.get("frequency"),
                "units": r.get("units"),
                "seasonal_adjustment": r.get("seasonal_adjustment"),
                "popularity": r.get("popularity"),
                "notes": ((r.get("notes") or "")[:300] or None),
            }
            for r in results[:limit]
        ],
    }


def get_macro_releases(
    series_id: str,
    recent_limit: int = 5,
    upcoming_limit: int = 5,
) -> dict[str, Any]:
    """Get recent and upcoming release dates for a FRED series' parent release.

    Args:
        series_id: FRED series ID or alias (see get_economic_series).
        recent_limit: Max past dates to return.
        upcoming_limit: Max upcoming dates to return.
    """
    resolved_id = _resolve_series_id(series_id)
    rel_payload, err = _fred_get("series/release", {"series_id": resolved_id})
    if err:
        return err
    releases = (rel_payload.get("releases") or []) if rel_payload else []
    if not releases:
        return _error(
            "release_not_found",
            f"No FRED release found for series '{series_id}' (resolved to '{resolved_id}').",
        )
    release = releases[0]
    release_id = release.get("id")

    dates_payload, err = _fred_get(
        "release/dates",
        {
            "release_id": release_id,
            "include_release_dates_with_no_data": "true",
            "sort_order": "desc",
            "limit": recent_limit + upcoming_limit + 5,
        },
    )
    if err:
        return err
    all_dates = sorted(
        {d["date"] for d in ((dates_payload.get("release_dates") or []) if dates_payload else [])}
    )
    today = date.today().isoformat()
    recent = [d for d in all_dates if d < today][-recent_limit:][::-1]
    upcoming = [d for d in all_dates if d >= today][:upcoming_limit]

    return {
        "status": "ok",
        "series_id": resolved_id,
        "requested_series_id": series_id,
        "release_id": release_id,
        "release_name": release.get("name"),
        "release_link": release.get("link"),
        "source": SOURCE,
        "recent_release_dates": recent,
        "upcoming_release_dates": upcoming,
    }


def get_derived_macro_measures(
    metrics: list[str],
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Compute macro measures locally from FRED series.

    Supported: yield_curve (10Y-2Y/10Y-3M spread + inversion), inflation_change
    (CPI MoM/YoY), rate_change (Fed Funds delta), credit_spread_change (HY OAS
    delta), growth_trend (real GDP QoQ annualized).

    Args:
        metrics: Metrics to compute, from the list above.
        start_date: ISO date, default 2 years back.
        end_date: ISO date, default today.
    """
    if not isinstance(metrics, list) or not metrics:
        return _error("metrics_required", "Provide at least one supported metric.")
    unsupported = sorted(set(metrics) - SUPPORTED_DERIVED_METRICS)
    if unsupported:
        return _error(
            "unsupported_metric",
            "Requested metrics are not supported.",
            unsupported_metrics=unsupported,
            supported_metrics=sorted(SUPPORTED_DERIVED_METRICS),
        )

    period = _parse_period(start_date, end_date)
    if isinstance(period, dict):
        return period
    resolved_start, resolved_end = period

    results: dict[str, Any] = {}
    unavailable: dict[str, str] = {}

    if "yield_curve" in metrics:
        y10, err10 = _fetch_series_values("DGS10", resolved_start, resolved_end)
        y2, err2 = _fetch_series_values("DGS2", resolved_start, resolved_end)
        y3m, err3m = _fetch_series_values("DGS3MO", resolved_start, resolved_end)
        if err10 or err2 or not y10 or not y2:
            unavailable["yield_curve"] = "10Y/2Y Treasury data unavailable for this window."
        else:
            latest_10y_date, latest_10y = y10[-1]
            _, latest_2y = y2[-1]
            spread_10y_2y_bps = round((latest_10y - latest_2y) * 100, 1)
            entry: dict[str, Any] = {
                "as_of": latest_10y_date,
                "10y_pct": latest_10y,
                "2y_pct": latest_2y,
                "10y_minus_2y_bps": spread_10y_2y_bps,
                "inverted_10y_2y": spread_10y_2y_bps < 0,
            }
            if not err3m and y3m:
                _, latest_3m = y3m[-1]
                spread_10y_3m_bps = round((latest_10y - latest_3m) * 100, 1)
                entry["3m_pct"] = latest_3m
                entry["10y_minus_3m_bps"] = spread_10y_3m_bps
                entry["inverted_10y_3m"] = spread_10y_3m_bps < 0
            results["yield_curve"] = entry

    if "inflation_change" in metrics:
        cpi, err = _fetch_series_values("CPIAUCSL", resolved_start, resolved_end)
        if err or not cpi or len(cpi) < 2:
            unavailable["inflation_change"] = "Insufficient CPI observations in window."
        else:
            latest_date, latest_val = cpi[-1]
            mom = round((latest_val / cpi[-2][1] - 1) * 100, 2)
            yoy = round((latest_val / cpi[-13][1] - 1) * 100, 2) if len(cpi) >= 13 else None
            results["inflation_change"] = {
                "as_of": latest_date,
                "series": "CPIAUCSL",
                "cpi_index": latest_val,
                "mom_pct": mom,
                "yoy_pct": yoy,
            }

    if "rate_change" in metrics:
        ff, err = _fetch_series_values("FEDFUNDS", resolved_start, resolved_end)
        if err or not ff or len(ff) < 2:
            unavailable["rate_change"] = "Insufficient Fed Funds observations in window."
        else:
            latest_date, latest_val = ff[-1]
            first_date, first_val = ff[0]
            results["rate_change"] = {
                "as_of": latest_date,
                "series": "FEDFUNDS",
                "latest_pct": latest_val,
                "window_start_date": first_date,
                "window_start_pct": first_val,
                "change_bps": round((latest_val - first_val) * 100, 1),
            }

    if "credit_spread_change" in metrics:
        hy, err = _fetch_series_values("BAMLH0A0HYM2", resolved_start, resolved_end)
        if err or not hy or len(hy) < 2:
            unavailable["credit_spread_change"] = (
                "Insufficient high-yield OAS observations in window."
            )
        else:
            latest_date, latest_val = hy[-1]
            first_date, first_val = hy[0]
            results["credit_spread_change"] = {
                "as_of": latest_date,
                "series": "BAMLH0A0HYM2",
                "latest_pct": latest_val,
                "window_start_date": first_date,
                "window_start_pct": first_val,
                "change_bps": round((latest_val - first_val) * 100, 1),
            }

    if "growth_trend" in metrics:
        gdp, err = _fetch_series_values("GDPC1", resolved_start, resolved_end)
        if err or not gdp or len(gdp) < 2:
            unavailable["growth_trend"] = "Insufficient real GDP observations in window."
        else:
            qoq_annualized = [
                round(((gdp[i][1] / gdp[i - 1][1]) ** 4 - 1) * 100, 2)
                for i in range(1, len(gdp))
                if gdp[i - 1][1]
            ]
            results["growth_trend"] = {
                "as_of": gdp[-1][0],
                "series": "GDPC1",
                "latest_qoq_annualized_pct": qoq_annualized[-1] if qoq_annualized else None,
                "avg_qoq_annualized_pct_over_window": (
                    round(sum(qoq_annualized) / len(qoq_annualized), 2)
                    if qoq_annualized
                    else None
                ),
                "quarters_observed": len(gdp),
            }

    status = "ok" if not unavailable else ("partial" if results else "error")
    return {
        "status": status,
        "source": SOURCE,
        "period": {"start_date": resolved_start, "end_date": resolved_end},
        "metrics": results,
        "unavailable_metrics": unavailable,
    }
