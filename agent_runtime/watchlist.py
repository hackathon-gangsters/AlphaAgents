"""Watchlist Store — the shared ticker list in one Redis hash (async).

A single hash (``alphaagent:runtime:watchlist``) whose fields are ticker
symbols and whose values are ``WatchEntry`` JSON.  ``put`` HSETs one entry,
``delete`` HDELs it, ``get`` HGETs one by symbol, and ``list`` HGETALLs the
whole set (symbol-sorted).  The list is shared and persistent (no TTL): the
price-scan cron and the dashboard read and write the same hash.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from agent_runtime.constants import WATCHLIST_KEY
from agent_runtime.watchlist_models import DEFAULT_THRESHOLD_PCT, WatchEntry

if TYPE_CHECKING:
    from redis.asyncio import Redis


class WatchlistStore:
    """Owns the Redis client and key scoping for the shared watchlist hash."""

    def __init__(self, client: Redis) -> None:
        self._r = client

    @staticmethod
    def _decode(raw: bytes | str) -> WatchEntry:
        if isinstance(raw, bytes):
            raw = raw.decode()
        entry = WatchEntry.model_validate_json(raw)
        # Existing Redis records may carry a formerly configurable threshold.
        # Normalize on read; the next write persists the fixed value.
        entry.threshold_pct = DEFAULT_THRESHOLD_PCT
        return entry

    async def list(self) -> list[WatchEntry]:
        """HGETALL every watched ticker, symbol-sorted."""
        entries = await self._r.hgetall(WATCHLIST_KEY)
        records = [self._decode(raw) for raw in entries.values()]
        records.sort(key=lambda entry: entry.symbol)
        return records

    async def get(self, symbol: str) -> WatchEntry | None:
        """HGET one entry by symbol, or ``None`` if not watched."""
        raw = await self._r.hget(WATCHLIST_KEY, symbol.strip().upper())
        return self._decode(raw) if raw is not None else None

    async def put(self, entry: WatchEntry) -> None:
        """HSET one entry (field=symbol) — add or overwrite."""
        await self._r.hset(WATCHLIST_KEY, entry.symbol, entry.model_dump_json())

    async def delete(self, symbol: str) -> bool:
        """HDEL one entry by symbol; return whether a field was removed."""
        removed = await self._r.hdel(WATCHLIST_KEY, symbol.strip().upper())
        return bool(removed)
