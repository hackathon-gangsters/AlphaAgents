"""Neutral trace client — runs inside the alphaagent-workflow sandbox.

Backends push activity events to the runtime-api collector
(``POST {TRACE_COLLECTOR_URL}/internal/trace/{K2_JOB_ID}``).  It is best-effort:
a failed post never breaks the agent run, and when the collector / job id are
unset (e.g. a standalone run or unit tests) ``emit`` is a no-op.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx

from agent_runtime.constants import ENV_JOB_ID, ENV_TRACE_COLLECTOR_URL
from agent_runtime.models import TraceEvent

logger = logging.getLogger(__name__)

_JOB_ID = os.environ.get(ENV_JOB_ID, "")
_COLLECTOR = os.environ.get(ENV_TRACE_COLLECTOR_URL, "").rstrip("/")

_client: httpx.AsyncClient | None = None
_actor: ContextVar[str | None] = ContextVar("trace_actor", default=None)
_attempt: ContextVar[int | None] = ContextVar("trace_attempt", default=None)
_execution_id: ContextVar[str | None] = ContextVar("trace_execution_id", default=None)


@contextmanager
def actor_scope(actor: str) -> Iterator[None]:
    """Attach an actor to neutral trace events within one async task."""
    token = _actor.set(actor)
    try:
        yield
    finally:
        _actor.reset(token)


@contextmanager
def attempt_scope(attempt: int) -> Iterator[None]:
    """Attach a one-based direct-agent attempt number to streamed output."""
    token = _attempt.set(attempt)
    try:
        yield
    finally:
        _attempt.reset(token)


@contextmanager
def execution_scope(execution_id: str) -> Iterator[None]:
    """Attach a validation execution ID to all nested trace events."""
    token = _execution_id.set(execution_id)
    try:
        yield
    finally:
        _execution_id.reset(token)


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=5.0)
    return _client


async def emit(event: TraceEvent) -> None:
    """Best-effort POST of one event to the collector (no-op if unconfigured)."""
    scoped_actor = _actor.get()
    updates: dict[str, object] = {}
    if scoped_actor and event.actor == "orchestrator":
        updates["actor"] = scoped_actor
    if event.attempt is None and (attempt := _attempt.get()) is not None:
        updates["attempt"] = attempt
    if event.execution_id is None and (execution_id := _execution_id.get()) is not None:
        updates["execution_id"] = execution_id
    if updates:
        event = event.model_copy(update=updates)
    if not _COLLECTOR or not _JOB_ID:
        return
    try:
        resp = await _get_client().post(
            f"{_COLLECTOR}/internal/trace/{_JOB_ID}",
            content=event.model_dump_json(),
            headers={"content-type": "application/json"},
        )
        if resp.status_code >= 400:
            logger.warning(
                "trace emit for %s got HTTP %s from collector",
                event.kind,
                resp.status_code,
            )
    except Exception as exc:  # noqa: BLE001 - tracing must never break the agent run
        logger.warning("trace emit failed for %s: %s", event.kind, exc)


async def emit_artifact(
    stage: str,
    payload: Any,
    *,
    artifact_kind: str,
    actor: str = "orchestrator",
) -> None:
    """Emit one compact, validated stage result for progressive UI rendering."""
    value = (
        payload.model_dump(mode="json") if hasattr(payload, "model_dump") else payload
    )
    envelope = {
        "schema_version": "1",
        "kind": artifact_kind,
        "payload": value,
    }
    await emit(
        TraceEvent(
            kind="artifact",
            actor=actor,
            name=stage,
            text=json.dumps(envelope, ensure_ascii=False, separators=(",", ":")),
        )
    )


def truncate(value: Any, limit: int = 500) -> str:
    """Stringify ``value`` and cap it to ``limit`` characters."""
    s = value if isinstance(value, str) else str(value)
    return s[:limit]


async def aclose() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None
