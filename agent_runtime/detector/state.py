"""Redis-backed detector state: the on/off switch, cursors, and dedup.

Three separate concerns share one store because they share one lifetime:

``enabled``   the runtime switches — one for detection, one for routing.  Absent
              means "fall back to the env boot default"; once written the flag
              wins, so start/stop needs no restart and survives one.
``budget``    per-day and per-symbol-per-day counters capping how many campaigns
              detections may start.
``cursor``    per detector, per symbol watermarks.  These make each scan a delta
              instead of a full replay, and they are what makes a cold start
              silent instead of a flood of historical events.
``fired``     one short-lived key per emitted ``event_id``.  This is the last
              dedup layer behind Inngest's own event idempotency.

Mirrors the ``TraceStore``/``EvidenceStore`` pattern: a thin class over an
already-configured async Redis client.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from agent_runtime.constants import (
    DETECTOR_CURSOR_PREFIX,
    DETECTOR_ENABLED_KEY,
    DETECTOR_EVENTS_KEY,
    DETECTOR_EVENTS_MAXLEN,
    DETECTOR_FIRED_TTL_SECONDS,
    DETECTOR_ROUTINGS_KEY,
    ROUTED_COUNTER_TTL_SECONDS,
    ROUTING_ENABLED_KEY,
    detector_cursor_key,
    detector_fired_key,
    routed_day_key,
    routed_symbol_key,
)
from agent_runtime.detector.config import (
    DETECTOR_ENABLED_DEFAULT,
    ROUTER_ENABLED_DEFAULT,
)
from agent_runtime.detector.models import DetectedEvent, RoutingOutcome

if TYPE_CHECKING:
    from redis.asyncio import Redis

logger = logging.getLogger(__name__)


class DetectorState:
    """Durable detector state bound to one async Redis client."""

    def __init__(self, client: Redis) -> None:
        self._r = client

    # --- on/off switch ------------------------------------------------------

    async def is_enabled(self) -> bool:
        """Whether automatic scanning is currently on.

        An unset key means no operator has decided yet, so the ``DETECTOR_ENABLED``
        boot default applies.  Any explicit enable/disable overrides it from then on.
        """
        raw = await self._r.get(DETECTOR_ENABLED_KEY)
        if raw is None:
            return DETECTOR_ENABLED_DEFAULT
        return _decode(raw) == "1"

    async def set_enabled(self, enabled: bool) -> None:
        """Turn automatic scanning on or off.  Takes effect on the next scan."""
        await self._r.set(DETECTOR_ENABLED_KEY, "1" if enabled else "0")

    async def is_routing_enabled(self) -> bool:
        """Whether detections may start campaigns.

        Separate from ``is_enabled``: detection is cheap and safe to leave on,
        while every routed event runs a full campaign.
        """
        raw = await self._r.get(ROUTING_ENABLED_KEY)
        if raw is None:
            return ROUTER_ENABLED_DEFAULT
        return _decode(raw) == "1"

    async def set_routing_enabled(self, enabled: bool) -> None:
        """Turn campaign routing on or off.  Takes effect on the next event."""
        await self._r.set(ROUTING_ENABLED_KEY, "1" if enabled else "0")

    # --- routing budget -----------------------------------------------------

    async def claim_routing_slot(
        self,
        symbol: str,
        *,
        event_day: str,
        budget_day: str,
        max_per_symbol: int,
        max_per_day: int,
    ) -> str | None:
        """Reserve capacity to start one campaign, or explain why not.

        Returns ``None`` when the slot is granted, otherwise a short reason.
        Both counters are ``INCR``-then-compare so the check and the claim are
        one atomic step; the router also runs at concurrency 1, so two events
        for the same symbol cannot interleave here.

        The two counters key on deliberately different days. ``event_day`` is the
        market session the event belongs to, because coalescing a price move and
        a volume spike is a statement about one session. ``budget_day`` is
        wall-clock today, because the cap is a statement about spending — an
        event detected today for an older session still costs today's budget.
        """
        symbol_key = routed_symbol_key(symbol, event_day)
        symbol_count = int(await self._r.incr(symbol_key))
        if symbol_count == 1:
            await self._r.expire(symbol_key, ROUTED_COUNTER_TTL_SECONDS)
        if symbol_count > max_per_symbol:
            return f"{symbol} already routed {max_per_symbol} time(s) for {event_day}"

        day_key = routed_day_key(budget_day)
        day_count = int(await self._r.incr(day_key))
        if day_count == 1:
            await self._r.expire(day_key, ROUTED_COUNTER_TTL_SECONDS)
        if day_count > max_per_day:
            return f"daily cap of {max_per_day} campaign(s) reached on {budget_day}"
        return None

    async def routing_counts(self, day: str) -> dict[str, int]:
        """Campaigns started today, for the status endpoint."""
        raw = await self._r.get(routed_day_key(day))
        return {"jobs_today": int(_decode(raw)) if raw is not None else 0}

    # --- cursors ------------------------------------------------------------

    async def get_cursor(self, detector: str, symbol: str) -> dict | None:
        """The watermark for one detector/symbol, or ``None`` before the first scan."""
        raw = await self._r.get(detector_cursor_key(detector, symbol))
        if raw is None:
            return None
        try:
            return json.loads(_decode(raw))
        except json.JSONDecodeError:
            logger.warning("discarding unreadable cursor for %s/%s", detector, symbol)
            return None

    async def set_cursor(self, detector: str, symbol: str, value: dict) -> None:
        """Advance a watermark.

        Callers must only reach here after a *successful* fetch — advancing a
        cursor on a failed provider call silently skips the window it covered.
        Cursors have no TTL: an expired cursor would look like a cold start and
        re-seed silently, which is safe but loses detection for that window.
        """
        await self._r.set(detector_cursor_key(detector, symbol), json.dumps(value))

    async def all_cursors(self) -> dict[str, dict]:
        """Every cursor, keyed ``<detector>:<symbol>`` (for the status endpoint)."""
        cursors: dict[str, dict] = {}
        async for key in self._r.scan_iter(match=f"{DETECTOR_CURSOR_PREFIX}*", count=200):
            name = _decode(key).removeprefix(DETECTOR_CURSOR_PREFIX)
            raw = await self._r.get(key)
            if raw is None:
                continue
            try:
                cursors[name] = json.loads(_decode(raw))
            except json.JSONDecodeError:
                continue
        return dict(sorted(cursors.items()))

    async def clear_cursors(self) -> int:
        """Forget every watermark, re-arming a cold start.  Returns keys removed.

        The next scan of each symbol will seed its cursor and fire nothing, so
        this resets the detector without replaying history as live events.
        """
        keys = [k async for k in self._r.scan_iter(match=f"{DETECTOR_CURSOR_PREFIX}*", count=200)]
        if not keys:
            return 0
        return int(await self._r.delete(*keys))

    # --- dedup + recent events ---------------------------------------------

    async def mark_fired(self, event_id: str) -> bool:
        """Claim an ``event_id``.  ``True`` on the first claim, ``False`` after.

        ``SET NX`` makes the check-and-claim atomic, so two overlapping scans
        cannot both emit the same event.
        """
        claimed = await self._r.set(
            detector_fired_key(event_id), "1", nx=True, ex=DETECTOR_FIRED_TTL_SECONDS
        )
        return bool(claimed)

    async def record_event(self, event: DetectedEvent) -> None:
        """Retain a detection for the status API (capped, newest first)."""
        await self._r.lpush(DETECTOR_EVENTS_KEY, event.model_dump_json())
        await self._r.ltrim(DETECTOR_EVENTS_KEY, 0, DETECTOR_EVENTS_MAXLEN - 1)

    async def recent_events(self, limit: int = 50) -> list[DetectedEvent]:
        """The most recent detections, newest first."""
        raws = await self._r.lrange(DETECTOR_EVENTS_KEY, 0, max(limit, 1) - 1)
        events: list[DetectedEvent] = []
        for raw in raws:
            try:
                events.append(DetectedEvent.model_validate_json(_decode(raw)))
            except Exception:  # noqa: BLE001 - skip an unreadable entry, keep the rest
                continue
        return events

    async def record_routing(self, outcome: RoutingOutcome) -> None:
        """Retain one routing decision, including the ones that started nothing.

        A skip is as worth seeing as a submission: it is how an operator learns
        the cap was hit rather than that detection stopped working.
        """
        await self._r.lpush(DETECTOR_ROUTINGS_KEY, outcome.model_dump_json())
        await self._r.ltrim(DETECTOR_ROUTINGS_KEY, 0, DETECTOR_EVENTS_MAXLEN - 1)

    async def recent_routings(self, limit: int = 50) -> list[RoutingOutcome]:
        """The most recent routing decisions, newest first."""
        raws = await self._r.lrange(DETECTOR_ROUTINGS_KEY, 0, max(limit, 1) - 1)
        outcomes: list[RoutingOutcome] = []
        for raw in raws:
            try:
                outcomes.append(RoutingOutcome.model_validate_json(_decode(raw)))
            except Exception:  # noqa: BLE001 - skip an unreadable entry, keep the rest
                continue
        return outcomes


def _decode(value: bytes | str) -> str:
    """Redis clients may or may not decode responses; accept either."""
    return value.decode() if isinstance(value, bytes) else value
