"""Detection rules.

Each rule is a pure function over already-fetched data plus the previous
cursor.  No network, no clock of its own, no Redis — so every threshold and
every cold-start boundary is testable with a fixture and no mocking.
"""

from agent_runtime.detector.detectors.base import DetectionOutcome
from agent_runtime.detector.detectors.earnings_release import detect_earnings_release
from agent_runtime.detector.detectors.filing_published import detect_filing_published
from agent_runtime.detector.detectors.price_move import detect_price_move
from agent_runtime.detector.detectors.volume_spike import detect_volume_spike

__all__ = [
    "DetectionOutcome",
    "detect_earnings_release",
    "detect_filing_published",
    "detect_price_move",
    "detect_volume_spike",
]
