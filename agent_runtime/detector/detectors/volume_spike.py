"""Unusual trading volume.

Compared against the *median* of the trailing window rather than the mean, so a
spike last week does not raise the bar enough to mask a spike today.  An
absolute floor skips illiquid names where the ratio is arithmetically large and
economically meaningless.
"""

from __future__ import annotations

import math
from datetime import date, datetime

import pandas as pd

from agent_runtime.detector.config import Thresholds
from agent_runtime.detector.detectors.base import DetectionOutcome
from agent_runtime.detector.models import DetectedEvent, EventKind
from agent_runtime.detector.providers.bars import SOURCE

DETECTOR_NAME = EventKind.VOLUME_SPIKE.value
# The volume ratio at which severity saturates at 1.0.
_SEVERITY_CEILING_RATIO = 10.0


def detect_volume_spike(
    symbol: str,
    bars: pd.DataFrame,
    cursor: dict | None,
    thresholds: Thresholds,
    observed_at: datetime,
) -> DetectionOutcome:
    """Fire when the latest session's volume dwarfs its trailing median."""
    session = pd.Timestamp(bars.index[-1]).date()
    last_seen = (cursor or {}).get("last_session")
    if last_seen and date.fromisoformat(last_seen) >= session:
        return DetectionOutcome()

    new_cursor = {"last_session": session.isoformat()}
    if cursor is None:
        return DetectionOutcome(cursor=new_cursor, cold_start=True)

    volume = bars["Volume"].astype(float)
    lookback = thresholds.lookback_sessions
    if len(volume) < lookback + 1:
        return DetectionOutcome(cursor=new_cursor)

    window = volume.iloc[-(lookback + 1) : -1]
    median = float(window.median())
    latest = float(volume.iloc[-1])
    if not math.isfinite(median) or median <= 0:
        return DetectionOutcome(cursor=new_cursor)

    ratio = latest / median
    if ratio < thresholds.volume_ratio or latest < thresholds.volume_floor:
        return DetectionOutcome(cursor=new_cursor)

    event = DetectedEvent(
        event_id=f"{DETECTOR_NAME}:{symbol}:{session.isoformat()}",
        kind=EventKind.VOLUME_SPIKE,
        symbol=symbol,
        observed_at=observed_at,
        event_date=session,
        severity=min(ratio / _SEVERITY_CEILING_RATIO, 1.0),
        headline=(
            f"{symbol} traded {ratio:.1f}x its {lookback}-session median volume "
            f"on {session.isoformat()}."
        ),
        data={
            "session": session.isoformat(),
            "volume": int(latest),
            "median_volume": int(median),
            "ratio": round(ratio, 4),
            "lookback_sessions": lookback,
        },
        source=SOURCE,
    )
    return DetectionOutcome(events=(event,), cursor=new_cursor)
