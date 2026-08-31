"""Event Detector.

Watches market conditions and the public record for the watched symbols and
emits one ``market/event.detected`` event per material change.

Nothing consumes that event yet.  Detection is deliberately complete on its own:
it decides *what changed*, and leaves *what should happen next* to a later
router, so the two can be built, tested, and reasoned about separately.

See ``docs/design/event-detector.md``.
"""

from agent_runtime.detector.models import (
    DetectedEvent,
    EventKind,
    ScanSummary,
    WatchItem,
    Watchlist,
)

__all__ = ["DetectedEvent", "EventKind", "ScanSummary", "WatchItem", "Watchlist"]
