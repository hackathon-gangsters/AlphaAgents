"""Redis Streams helpers for job trace events.

One stream per job (``alphaagent:runtime:trace:{job_id}``).  ``append_event`` XADDs
(capped + TTL); ``read_all`` XRANGEs the whole history; ``stream_events``
replays then live-tails (XREAD BLOCK) until a terminal ``done`` event.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from agent_runtime.constants import (
    TRACE_MAXLEN,
    TRACE_TTL_SECONDS,
    trace_stream_key,
)
from agent_runtime.models import TraceEvent

_FIELD = "e"


def _decode(fields: dict) -> TraceEvent:
    raw = fields.get(b"e")
    if raw is None:
        raw = fields.get(_FIELD)
    if isinstance(raw, bytes):
        raw = raw.decode()
    return TraceEvent.model_validate_json(raw)


async def append_event(redis: Any, job_id: str, event: TraceEvent) -> None:
    """XADD one event (capped) and refresh the stream TTL."""
    key = trace_stream_key(job_id)
    await redis.xadd(
        key, {_FIELD: event.model_dump_json()}, maxlen=TRACE_MAXLEN, approximate=True
    )
    await redis.expire(key, TRACE_TTL_SECONDS)


async def read_all(redis: Any, job_id: str) -> list[TraceEvent]:
    """Return the full stored trace (for JobRecord.trace / SSE replay)."""
    entries = await redis.xrange(trace_stream_key(job_id))
    return [_decode(fields) for _id, fields in entries]


async def stream_events(
    redis: Any, job_id: str, block_ms: int = 5_000
) -> AsyncIterator[TraceEvent]:
    """Replay stored events, then live-tail new ones until a ``done`` event."""
    key = trace_stream_key(job_id)
    last_id = "0"
    for entry_id, fields in await redis.xrange(key):
        last_id = entry_id
        event = _decode(fields)
        yield event
        if event.kind == "done":
            return

    while True:
        resp = await redis.xread({key: last_id}, block=block_ms, count=50)
        if not resp:
            continue  # block timeout — keep waiting for new events
        for _stream, entries in resp:
            for entry_id, fields in entries:
                last_id = entry_id
                event = _decode(fields)
                yield event
                if event.kind == "done":
                    return
