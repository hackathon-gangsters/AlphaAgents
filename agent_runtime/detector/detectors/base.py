"""Shared result type for the detection rules."""

from __future__ import annotations

from dataclasses import dataclass, field

from agent_runtime.detector.models import DetectedEvent


@dataclass(frozen=True)
class DetectionOutcome:
    """What one rule concluded for one symbol.

    ``cursor`` is separate from ``events`` on purpose.  A rule that examined the
    data and found nothing still needs to advance its watermark, while a rule
    that could not evaluate the data must leave it alone — advancing past an
    unexamined window silently drops whatever was in it.

    ``cold_start`` marks the first scan of a symbol, which seeds the cursor and
    deliberately fires nothing.  Without it the first run would replay months of
    history as live events.
    """

    events: tuple[DetectedEvent, ...] = field(default=())
    cursor: dict | None = None  # None -> leave the stored cursor unchanged
    cold_start: bool = False
