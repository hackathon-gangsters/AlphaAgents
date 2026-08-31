"""Earnings calendar rows for the earnings-release detector.

The detector fires on the *release*, not on the scheduled date, so what matters
here is whether a reported EPS figure exists yet.  ``get_earnings_dates``
returns both scheduled and reported quarters in one frame, which makes the
null-to-non-null transition on ``Reported EPS`` the natural edge trigger.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

SOURCE = "Yahoo Finance via yfinance"

# yfinance has renamed these columns between releases; accept any known spelling.
_ESTIMATE_COLUMNS = ("EPS Estimate", "epsEstimate", "Estimate")
_ACTUAL_COLUMNS = ("Reported EPS", "epsActual", "Reported")
_SURPRISE_COLUMNS = ("Surprise(%)", "Surprise (%)", "surprisePercent")


@dataclass(frozen=True)
class EarningsRow:
    """One quarter on the earnings calendar."""

    period_key: str  # ISO date of the earnings event — the cursor's identity
    eps_estimate: float | None
    eps_actual: float | None  # None while the quarter is still only scheduled
    surprise_pct: float | None

    @property
    def reported(self) -> bool:
        return self.eps_actual is not None


def _column(frame: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
    for name in candidates:
        if name in frame.columns:
            return name
    return None


def _number(value: object) -> float | None:
    """Coerce a cell to a float, treating NaN and non-numerics as absent."""
    if value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def fetch_earnings(
    symbol: str, *, limit: int = 12
) -> tuple[tuple[EarningsRow, ...], str | None]:
    """Fetch recent and upcoming earnings rows for one symbol.

    Returns:
        ``(rows, error)`` — rows newest-first, or an empty tuple and a message.
    """
    ticker = symbol.strip().upper()
    try:
        frame = yf.Ticker(ticker).get_earnings_dates(limit=limit)
    except Exception as exc:  # noqa: BLE001 - a provider outage is not a bug
        return (), f"earnings lookup failed: {type(exc).__name__}: {exc}"

    if frame is None or getattr(frame, "empty", True):
        return (), "no earnings calendar returned"

    estimate_col = _column(frame, _ESTIMATE_COLUMNS)
    actual_col = _column(frame, _ACTUAL_COLUMNS)
    if actual_col is None:
        return (), f"earnings frame has no reported-EPS column: {list(frame.columns)}"
    surprise_col = _column(frame, _SURPRISE_COLUMNS)

    rows: list[EarningsRow] = []
    for index, record in frame.iterrows():
        try:
            period_key = pd.Timestamp(index).date().isoformat()
        except (TypeError, ValueError):
            continue
        rows.append(
            EarningsRow(
                period_key=period_key,
                eps_estimate=_number(record.get(estimate_col)) if estimate_col else None,
                eps_actual=_number(record.get(actual_col)),
                surprise_pct=_number(record.get(surprise_col)) if surprise_col else None,
            )
        )
    return tuple(sorted(rows, key=lambda row: row.period_key, reverse=True)), None
