"""Earnings released.

An edge trigger on the data, not a check against the calendar date: fire when a
quarter's reported EPS first appears.  That stays correct when a company moves,
delays, or pre-releases its results, none of which a date comparison handles.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime

from agent_runtime.detector.detectors.base import DetectionOutcome
from agent_runtime.detector.models import DetectedEvent, EventKind
from agent_runtime.detector.providers.earnings import SOURCE, EarningsRow

DETECTOR_NAME = EventKind.EARNINGS_RELEASE.value
# Quarters retained in the cursor.  Six years of quarters is far more than the
# provider ever returns, so nothing can fall out of the window and re-fire.
_MAX_REMEMBERED_PERIODS = 24
_BASE_SEVERITY = 0.4
# The surprise magnitude at which severity saturates at 1.0.
_SEVERITY_CEILING_SURPRISE_PCT = 50.0


def _severity(surprise_pct: float | None) -> float:
    """Rank by surprise magnitude; an unknown surprise sits mid-scale."""
    if surprise_pct is None:
        return 0.5
    scaled = abs(surprise_pct) / _SEVERITY_CEILING_SURPRISE_PCT
    return min(_BASE_SEVERITY + scaled * (1.0 - _BASE_SEVERITY), 1.0)


def _headline(symbol: str, row: EarningsRow) -> str:
    parts = [f"{symbol} reported {row.period_key} earnings"]
    if row.eps_actual is not None:
        detail = f"EPS {row.eps_actual:g}"
        if row.eps_estimate is not None:
            detail += f" vs {row.eps_estimate:g} estimated"
        if row.surprise_pct is not None:
            detail += f" ({row.surprise_pct:+.1f}% surprise)"
        parts.append(detail)
    return ": ".join(parts) + "."


def detect_earnings_release(
    symbol: str,
    rows: Sequence[EarningsRow],
    cursor: dict | None,
    observed_at: datetime,
) -> DetectionOutcome:
    """Fire once per quarter whose reported EPS has newly appeared."""
    reported = {row.period_key for row in rows if row.reported}

    if cursor is None:
        return DetectionOutcome(
            cursor={"reported": sorted(reported)[-_MAX_REMEMBERED_PERIODS:]},
            cold_start=True,
        )

    seen = set(cursor.get("reported") or ())
    new_periods = reported - seen
    new_cursor = {"reported": sorted(seen | reported)[-_MAX_REMEMBERED_PERIODS:]}
    if not new_periods:
        return DetectionOutcome(cursor=new_cursor)

    events = tuple(
        DetectedEvent(
            event_id=f"{DETECTOR_NAME}:{symbol}:{row.period_key}",
            kind=EventKind.EARNINGS_RELEASE,
            symbol=symbol,
            observed_at=observed_at,
            event_date=date.fromisoformat(row.period_key),
            severity=_severity(row.surprise_pct),
            headline=_headline(symbol, row),
            data={
                "period_key": row.period_key,
                "eps_estimate": row.eps_estimate,
                "eps_actual": row.eps_actual,
                "surprise_pct": row.surprise_pct,
            },
            source=SOURCE,
        )
        for row in sorted(rows, key=lambda r: r.period_key, reverse=True)
        if row.period_key in new_periods
    )
    return DetectionOutcome(events=events, cursor=new_cursor)
