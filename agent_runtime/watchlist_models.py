"""Typed contracts for the shared ticker watchlist.

``WatchEntry`` is the persisted record (one per symbol in the shared Redis hash);
``AddTickerRequest`` is the API input for ``POST /watchlist``.  Both are plain
Pydantic so they round-trip through JSON in Redis and over HTTP unchanged.
"""

from __future__ import annotations

import time

from pydantic import BaseModel, Field, field_validator


class WatchEntry(BaseModel):
    """One watched ticker plus its price-scan bookkeeping."""

    symbol: str
    threshold_pct: float  # absolute price-move percentage that fires an analyst run
    reference_price: float | None = None
    last_close: float | None = None
    last_change_pct: float | None = None  # baseline-drift move; drives the trigger
    last_daily_change_pct: float | None = None  # live move vs prior close; display only
    last_checked_at: float | None = None
    last_triggered_at: float | None = None
    last_job_id: str | None = None
    added_at: float = Field(default_factory=time.time)

    @field_validator("symbol")
    @classmethod
    def _normalise_symbol(cls, symbol: str) -> str:
        cleaned = symbol.strip().upper()
        if not cleaned:
            raise ValueError("symbol must not be empty")
        return cleaned

    @field_validator("threshold_pct")
    @classmethod
    def _threshold_must_be_positive(cls, threshold_pct: float) -> float:
        if threshold_pct <= 0:
            raise ValueError("threshold_pct must be greater than zero")
        return threshold_pct


# Fixed absolute price move that fires an analyst run. ``threshold_pct`` stays
# on the wire and in Redis so existing callers and records remain compatible,
# but it is no longer user-configurable.
DEFAULT_THRESHOLD_PCT = 5.0


class AddTickerRequest(BaseModel):
    """Input for ``POST /watchlist`` with a compatibility-only threshold field."""

    symbol: str
    threshold_pct: float | None = None
