"""Environment-driven configuration for the Event Detector.

Thresholds and cron schedules live here rather than in the detector rules so a
demo can be retuned through ``.env`` without a rebuild.  The watchlist is read
from disk on every scan (it is a few hundred bytes), so editing the file takes
effect on the next run without restarting the service.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from agent_runtime.constants import (
    DEFAULT_DETECTOR_CRON_EARNINGS,
    DEFAULT_DETECTOR_CRON_FILINGS,
    DEFAULT_DETECTOR_CRON_PRICE_VOLUME,
    DEFAULT_DETECTOR_ENABLED,
    DEFAULT_DETECTOR_FILING_FORMS,
    DEFAULT_DETECTOR_LOOKBACK_SESSIONS,
    DEFAULT_DETECTOR_PRICE_FLOOR_PCT,
    DEFAULT_DETECTOR_PRICE_SIGMA,
    DEFAULT_DETECTOR_VOLUME_FLOOR,
    DEFAULT_DETECTOR_VOLUME_RATIO,
    DEFAULT_DETECTOR_WATCHLIST,
    DEFAULT_ROUTER_ENABLED,
    DEFAULT_ROUTER_MAX_JOBS_PER_DAY,
    DEFAULT_ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY,
    DEFAULT_ROUTER_MIN_SEVERITY,
    ENV_DETECTOR_CRON_EARNINGS,
    ENV_DETECTOR_CRON_FILINGS,
    ENV_DETECTOR_CRON_PRICE_VOLUME,
    ENV_DETECTOR_ENABLED,
    ENV_DETECTOR_FILING_FORMS,
    ENV_DETECTOR_LOOKBACK_SESSIONS,
    ENV_DETECTOR_PRICE_FLOOR_PCT,
    ENV_DETECTOR_PRICE_SIGMA,
    ENV_DETECTOR_VOLUME_FLOOR,
    ENV_DETECTOR_VOLUME_RATIO,
    ENV_DETECTOR_WATCHLIST,
    ENV_ROUTER_ENABLED,
    ENV_ROUTER_MAX_JOBS_PER_DAY,
    ENV_ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY,
    ENV_ROUTER_MIN_SEVERITY,
    ENV_SEC_USER_AGENT,
)
from agent_runtime.detector.models import EventKind, WatchItem, Watchlist

logger = logging.getLogger(__name__)

_TRUTHY = ("1", "true", "yes", "on")


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in _TRUTHY


# --- Boot default for the on/off switch -------------------------------------
# This is only the *initial* value.  Once an operator calls /detector/enable or
# /detector/disable the Redis flag wins, so the switch survives a restart and
# does not need one to flip.  See ``DetectorState.is_enabled``.
DETECTOR_ENABLED_DEFAULT: bool = _flag(ENV_DETECTOR_ENABLED, DEFAULT_DETECTOR_ENABLED)

WATCHLIST_PATH: str = os.getenv(ENV_DETECTOR_WATCHLIST, DEFAULT_DETECTOR_WATCHLIST)

# --- Boot default for the routing switch ------------------------------------
# Separate from DETECTOR_ENABLED, and separately overridable at runtime.
# Detection costs one Redis write; every routed event runs a full campaign, so
# the expensive half must be switchable on its own.  Off by default.
ROUTER_ENABLED_DEFAULT: bool = _flag(ENV_ROUTER_ENABLED, DEFAULT_ROUTER_ENABLED)

# Cron schedules are read at import time because Inngest registers them with the
# function.  Changing one needs a restart so the app re-syncs.
CRON_PRICE_VOLUME: str = os.getenv(
    ENV_DETECTOR_CRON_PRICE_VOLUME, DEFAULT_DETECTOR_CRON_PRICE_VOLUME
)
CRON_EARNINGS: str = os.getenv(ENV_DETECTOR_CRON_EARNINGS, DEFAULT_DETECTOR_CRON_EARNINGS)
CRON_FILINGS: str = os.getenv(ENV_DETECTOR_CRON_FILINGS, DEFAULT_DETECTOR_CRON_FILINGS)

# The SEC blocks requests without a descriptive User-Agent.  There is no default
# worth guessing: an unset value makes the EDGAR provider fail loudly rather
# than hammer sec.gov with an anonymous agent.
SEC_USER_AGENT: str = os.getenv(ENV_SEC_USER_AGENT, "").strip()


@dataclass(frozen=True)
class Thresholds:
    """The numbers the detector rules compare against."""

    # A flat percentage threshold is wrong across a mixed watchlist: 3% is
    # unremarkable for a high-beta name and extraordinary for a defensive one.
    # Fire on a move measured in the symbol's *own* recent volatility, with an
    # absolute floor so quiet names do not fire on rounding noise.
    price_sigma: float = DEFAULT_DETECTOR_PRICE_SIGMA
    price_floor_pct: float = DEFAULT_DETECTOR_PRICE_FLOOR_PCT
    # Median, not mean, so a spike last week does not mask a spike today.
    volume_ratio: float = DEFAULT_DETECTOR_VOLUME_RATIO
    volume_floor: int = DEFAULT_DETECTOR_VOLUME_FLOOR
    lookback_sessions: int = DEFAULT_DETECTOR_LOOKBACK_SESSIONS


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        logger.warning("%s=%r is not a number; using %s", name, raw, default)
        return default


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        logger.warning("%s=%r is not an integer; using %s", name, raw, default)
        return default


def load_thresholds() -> Thresholds:
    """Read the detector thresholds from the environment."""
    return Thresholds(
        price_sigma=_float_env(ENV_DETECTOR_PRICE_SIGMA, DEFAULT_DETECTOR_PRICE_SIGMA),
        price_floor_pct=_float_env(
            ENV_DETECTOR_PRICE_FLOOR_PCT, DEFAULT_DETECTOR_PRICE_FLOOR_PCT
        ),
        volume_ratio=_float_env(ENV_DETECTOR_VOLUME_RATIO, DEFAULT_DETECTOR_VOLUME_RATIO),
        volume_floor=_int_env(ENV_DETECTOR_VOLUME_FLOOR, DEFAULT_DETECTOR_VOLUME_FLOOR),
        lookback_sessions=_int_env(
            ENV_DETECTOR_LOOKBACK_SESSIONS, DEFAULT_DETECTOR_LOOKBACK_SESSIONS
        ),
    )


def watched_filing_forms() -> frozenset[str]:
    """SEC form types the filing detector reacts to."""
    raw = os.getenv(ENV_DETECTOR_FILING_FORMS, DEFAULT_DETECTOR_FILING_FORMS)
    return frozenset(form.strip().upper() for form in raw.split(",") if form.strip())


def _parse_document(payload: dict) -> Watchlist:
    """Build a ``Watchlist`` from the parsed file body."""
    raw_defaults = payload.get("defaults") or {}
    if isinstance(raw_defaults, dict):
        raw_defaults = raw_defaults.get("detectors")
    defaults = (
        tuple(EventKind(kind) for kind in raw_defaults)
        if raw_defaults
        else tuple(EventKind)
    )

    items: list[WatchItem] = []
    for entry in payload.get("symbols") or ():
        # A bare string is allowed so a throwaway watchlist stays one line.
        if isinstance(entry, str):
            items.append(WatchItem(symbol=entry.strip().upper()))
            continue
        symbol = str(entry.get("symbol", "")).strip().upper()
        if not symbol:
            logger.warning("watchlist entry without a symbol, skipped: %r", entry)
            continue
        detectors = entry.get("detectors")
        cik = entry.get("cik")
        items.append(
            WatchItem(
                symbol=symbol,
                # Normalize to the 10-digit zero-padded form EDGAR expects.
                cik=str(cik).strip().zfill(10) if cik else None,
                detectors=(
                    tuple(EventKind(kind) for kind in detectors)
                    if detectors is not None
                    else None
                ),
            )
        )
    return Watchlist(items=tuple(items), defaults=defaults)


def load_watchlist(path: str | Path | None = None) -> Watchlist:
    """Read and parse the watchlist file.

    A missing or malformed file yields an empty watchlist and a log line rather
    than an exception: a bad edit should stop the detector finding anything, not
    take the runtime API down with it.
    """
    target = Path(path or WATCHLIST_PATH)
    try:
        text = target.read_text()
    except OSError as exc:
        logger.warning("watchlist %s could not be read (%s); watching nothing", target, exc)
        return Watchlist()

    try:
        if target.suffix.lower() == ".json":
            payload = json.loads(text)
        else:
            # PyYAML ships with langchain-core, already a direct dependency.
            import yaml

            payload = yaml.safe_load(text)
        if not isinstance(payload, dict):
            raise ValueError("watchlist must be a mapping with a 'symbols' key")
        return _parse_document(payload)
    except Exception as exc:  # noqa: BLE001 - a bad watchlist must not crash the API
        logger.warning("watchlist %s could not be parsed (%s); watching nothing", target, exc)
        return Watchlist()


@dataclass(frozen=True)
class RoutingLimits:
    """Guards on how many campaigns detections may start.

    ``SANDBOX_CONCURRENCY`` is 3 and each full campaign runs several model calls
    plus backtests, so a market-wide selloff across a large watchlist could
    otherwise queue far more work than the runtime — or the budget — can absorb.
    """

    min_severity: float = DEFAULT_ROUTER_MIN_SEVERITY
    max_jobs_per_day: int = DEFAULT_ROUTER_MAX_JOBS_PER_DAY
    max_jobs_per_symbol_per_day: int = DEFAULT_ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY


def load_routing_limits() -> RoutingLimits:
    """Read the routing guards from the environment."""
    return RoutingLimits(
        min_severity=_float_env(ENV_ROUTER_MIN_SEVERITY, DEFAULT_ROUTER_MIN_SEVERITY),
        max_jobs_per_day=_int_env(
            ENV_ROUTER_MAX_JOBS_PER_DAY, DEFAULT_ROUTER_MAX_JOBS_PER_DAY
        ),
        max_jobs_per_symbol_per_day=_int_env(
            ENV_ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY,
            DEFAULT_ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY,
        ),
    )
