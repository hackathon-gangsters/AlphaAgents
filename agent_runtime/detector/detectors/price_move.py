"""Large daily price move.

Measured in the symbol's own recent volatility rather than as a flat percentage:
a 3% day is unremarkable for a high-beta name and extraordinary for a defensive
one, so a single percentage threshold would fire constantly on the former and
never on the latter.  An absolute floor keeps very quiet names from firing on
noise that is technically many sigma but economically nothing.
"""

from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np
import pandas as pd

from agent_runtime.detector.config import Thresholds
from agent_runtime.detector.detectors.base import DetectionOutcome
from agent_runtime.detector.models import DetectedEvent, EventKind
from agent_runtime.detector.providers.bars import SOURCE

DETECTOR_NAME = EventKind.PRICE_MOVE.value
# The z-score at which severity saturates at 1.0.
_SEVERITY_CEILING_SIGMA = 6.0


def _session_of(bars: pd.DataFrame) -> date:
    return pd.Timestamp(bars.index[-1]).date()


def detect_price_move(
    symbol: str,
    bars: pd.DataFrame,
    cursor: dict | None,
    thresholds: Thresholds,
    observed_at: datetime,
) -> DetectionOutcome:
    """Fire when the latest session's return is a large multiple of recent vol."""
    session = _session_of(bars)
    last_seen = (cursor or {}).get("last_session")
    if last_seen and date.fromisoformat(last_seen) >= session:
        # Already evaluated this session; nothing new to look at.
        return DetectionOutcome()

    new_cursor = {"last_session": session.isoformat()}
    if cursor is None:
        return DetectionOutcome(cursor=new_cursor, cold_start=True)

    close = bars["Close"].astype(float)
    lookback = thresholds.lookback_sessions
    log_returns = np.log(close).diff().dropna()
    if len(log_returns) < lookback + 1:
        # Not enough history to judge; advance anyway so we do not retry forever.
        return DetectionOutcome(cursor=new_cursor)

    # The window ends at t-1 so the event cannot inflate its own volatility.
    window = log_returns.iloc[-(lookback + 1) : -1]
    sigma = float(window.std(ddof=1))
    if not math.isfinite(sigma) or sigma <= 0:
        return DetectionOutcome(cursor=new_cursor)

    log_return = float(log_returns.iloc[-1])
    z_score = log_return / sigma
    simple_return_pct = float(close.iloc[-1] / close.iloc[-2] - 1) * 100

    if abs(z_score) < thresholds.price_sigma:
        return DetectionOutcome(cursor=new_cursor)
    if abs(simple_return_pct) < thresholds.price_floor_pct:
        return DetectionOutcome(cursor=new_cursor)

    direction = "rose" if simple_return_pct > 0 else "fell"
    event = DetectedEvent(
        event_id=f"{DETECTOR_NAME}:{symbol}:{session.isoformat()}",
        kind=EventKind.PRICE_MOVE,
        symbol=symbol,
        observed_at=observed_at,
        event_date=session,
        severity=min(abs(z_score) / _SEVERITY_CEILING_SIGMA, 1.0),
        headline=(
            f"{symbol} {direction} {abs(simple_return_pct):.2f}% on "
            f"{session.isoformat()}, a {abs(z_score):.1f}-sigma move against its "
            f"{lookback}-session volatility."
        ),
        data={
            "session": session.isoformat(),
            "close": round(float(close.iloc[-1]), 4),
            "prev_close": round(float(close.iloc[-2]), 4),
            "return_pct": round(simple_return_pct, 4),
            "sigma_pct": round(sigma * 100, 4),
            "z_score": round(z_score, 4),
            "lookback_sessions": lookback,
        },
        source=SOURCE,
    )
    return DetectionOutcome(events=(event,), cursor=new_cursor)
