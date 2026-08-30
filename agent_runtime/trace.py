"""Trace Store — per-job trace events in a Redis Stream (async).

One stream per job (``alphaagent:runtime:trace:{job_id}``).  ``append_event``
XADDs (capped + TTL); ``read_all`` XRANGEs the whole history; ``stream_events``
replays then live-tails (XREAD BLOCK) until a terminal ``done`` event.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from redis.exceptions import TimeoutError as RedisTimeoutError

from agent_runtime.constants import (
    TRACE_MAXLEN,
    TRACE_TTL_SECONDS,
    trace_stream_key,
)
from agent_runtime.models import TraceEvent

if TYPE_CHECKING:
    from redis.asyncio import Redis

_FIELD = "e"


class TraceStore:
    """Owns the Redis client, key scoping, cap, and TTL for a job's trace."""

    def __init__(
        self,
        client: Redis,
        maxlen: int = TRACE_MAXLEN,
        ttl_seconds: int = TRACE_TTL_SECONDS,
    ) -> None:
        self._r = client
        self._maxlen = maxlen
        self._ttl = ttl_seconds

    def _key(self, job_id: str) -> str:
        return trace_stream_key(job_id)

    @staticmethod
    def _decode(fields: dict) -> TraceEvent:
        raw = fields.get(b"e")
        if raw is None:
            raw = fields.get(_FIELD)
        if isinstance(raw, bytes):
            raw = raw.decode()
        return TraceEvent.model_validate_json(raw)

    async def append_event(self, job_id: str, event: TraceEvent) -> None:
        """XADD one event (capped) and refresh the stream TTL."""
        key = self._key(job_id)
        await self._r.xadd(
            key,
            {_FIELD: event.model_dump_json()},
            maxlen=self._maxlen,
            approximate=True,
        )
        await self._r.expire(key, self._ttl)

    async def read_all(self, job_id: str) -> list[TraceEvent]:
        """Return the full stored trace (for SSE replay)."""
        entries = await self._r.xrange(self._key(job_id))
        return [self._decode(fields) for _id, fields in entries]

    async def stream_events(
        self, job_id: str, block_ms: int = 5_000
    ) -> AsyncIterator[TraceEvent]:
        """Replay stored events, then live-tail new ones until a ``done`` event."""
        key = self._key(job_id)
        last_id = "0"
        for entry_id, fields in await self._r.xrange(key):
            last_id = entry_id
            event = self._decode(fields)
            yield event
            if event.kind == "done":
                return

        while True:
            try:
                resp = await self._r.xread(
                    {key: last_id}, block=block_ms, count=50
                )
            except RedisTimeoutError:
                # Some deployments configure the Redis socket timeout at the
                # same duration as this blocking read. Treat that race like an
                # empty poll so the SSE response stays alive for the next event.
                continue
            if not resp:
                continue  # block timeout — keep waiting for new events
            for _stream, entries in resp:
                for entry_id, fields in entries:
                    last_id = entry_id
                    event = self._decode(fields)
                    yield event
                    if event.kind == "done":
                        return
