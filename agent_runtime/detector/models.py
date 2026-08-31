"""Typed contracts for the Event Detector.

``DetectedEvent`` is the module's only output.  It is deliberately the same
shape of artifact the rest of the runtime passes across boundaries: measured
values and the context needed to interpret them, no raw provider payloads.

Nothing consumes ``DetectedEvent`` yet.  Keeping it a frozen, self-describing
record means a future router (or a person reading ``GET /detector/events``) has
everything needed to decide what a change warrants.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class EventKind(str, Enum):
    """What kind of change the detector observed."""

    PRICE_MOVE = "price_move"
    VOLUME_SPIKE = "volume_spike"
    EARNINGS_RELEASE = "earnings_release"
    FILING_PUBLISHED = "filing_published"


class DetectedEvent(BaseModel):
    """One material change observed for one watched symbol.

    ``event_id`` is derived from the underlying change rather than generated,
    so the same change always produces the same id.  Every dedup layer keys off
    it: Inngest event idempotency, the Redis fired-key, and any future consumer.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    kind: EventKind
    symbol: str
    observed_at: datetime  # when the detector saw it
    event_date: date  # the trading session or filing date it belongs to
    severity: float = Field(ge=0.0, le=1.0)  # normalized within kind
    headline: str  # one line, readable by a person or a model
    data: dict  # kind-specific measured values
    source: str  # provider attribution


class WatchItem(BaseModel):
    """One symbol on the watchlist, with the detectors that apply to it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str
    # SEC Central Index Key.  Optional: it is resolved from the SEC ticker map
    # when absent, but pinning it keeps a demo deterministic and offline-safe.
    cik: str | None = None
    detectors: tuple[EventKind, ...] | None = None  # None -> the file's defaults

    def wants(self, kind: EventKind, defaults: tuple[EventKind, ...]) -> bool:
        """Whether this symbol opts in to ``kind``."""
        return kind in (self.detectors if self.detectors is not None else defaults)


class Watchlist(BaseModel):
    """The parsed watchlist file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    items: tuple[WatchItem, ...] = ()
    defaults: tuple[EventKind, ...] = tuple(EventKind)

    def for_kind(self, kind: EventKind) -> tuple[WatchItem, ...]:
        """The watch items that opt in to one detector."""
        return tuple(item for item in self.items if item.wants(kind, self.defaults))


class ScanSummary(BaseModel):
    """What one scan run did — the Inngest function's return value.

    This is the record an operator reads to answer "is the detector working?",
    so it distinguishes *nothing changed* (``detected: 0``) from *nothing ran*
    (``status`` other than ``completed``).
    """

    model_config = ConfigDict(extra="forbid")

    scan: str
    status: str  # completed | disabled | not_requested | empty_watchlist
    symbols_checked: int = 0
    detected: int = 0  # events the rules fired
    emitted: int = 0  # events that survived dedup and were sent
    cold_starts: int = 0  # symbols whose cursor was seeded, firing nothing
    errors: dict[str, str] = Field(default_factory=dict)  # symbol -> message
    events: list[DetectedEvent] = Field(default_factory=list)


class RoutingOutcome(BaseModel):
    """What the router decided for one detected event.

    Returned by the routing function (so it is legible in the Inngest dashboard)
    and retained for ``GET /detector/routings``, which is how an operator answers
    "did that detection actually start anything?".
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    symbol: str
    # submitted | routing_disabled | below_severity | capped | invalid_event
    status: str
    job_id: str | None = None
    reason: str | None = None
    decided_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
