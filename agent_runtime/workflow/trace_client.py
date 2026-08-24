"""Trace client — runs inside the k2-workflow sandbox.

Antigravity hooks + the streaming loop push activity events to the runtime-api
collector (``POST {TRACE_COLLECTOR_URL}/internal/trace/{K2_JOB_ID}``).  It is
best-effort: a failed post never breaks the agent run, and when the collector /
job id are unset (e.g. a standalone run or unit tests) ``emit`` is a no-op.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from google.antigravity import types
from google.antigravity.hooks import hooks

from agent_runtime.constants import ENV_JOB_ID, ENV_TRACE_COLLECTOR_URL
from agent_runtime.models import TraceEvent

logger = logging.getLogger(__name__)

_JOB_ID = os.environ.get(ENV_JOB_ID, "")
_COLLECTOR = os.environ.get(ENV_TRACE_COLLECTOR_URL, "").rstrip("/")
_START_SUBAGENT = types.BuiltinTools.START_SUBAGENT.value

_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=5.0)
    return _client


async def emit(event: TraceEvent) -> None:
    """Best-effort POST of one event to the collector (no-op if unconfigured)."""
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


def _truncate(value: Any, limit: int = 500) -> str:
    """Stringify ``value`` and cap it to ``limit`` characters."""
    s = value if isinstance(value, str) else str(value)
    return s[:limit]


def _tool_call_event(data: types.ToolCall) -> TraceEvent:
    if data.name == _START_SUBAGENT:
        name = data.args.get("name") if isinstance(data.args, dict) else None
        return TraceEvent(kind="subagent_start", name=name, text=_truncate(data.args))
    return TraceEvent(kind="tool_call", name=data.name, text=_truncate(data.args))


def _tool_result_event(data: types.ToolResult) -> TraceEvent:
    kind = "subagent_end" if data.name == _START_SUBAGENT else "tool_result"
    return TraceEvent(kind=kind, name=data.name, text=_truncate(data.result, 2000))


@hooks.pre_tool_call_decide
async def _on_tool_call(data: types.ToolCall) -> types.HookResult:
    await emit(_tool_call_event(data))
    return types.HookResult(allow=True)


@hooks.post_tool_call
async def _on_tool_result(data: types.ToolResult) -> None:
    await emit(_tool_result_event(data))


TRACE_HOOKS = [_on_tool_call, _on_tool_result]


async def aclose() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None
