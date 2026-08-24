"""Tests for the in-container trace client (event mapping + emit no-op)."""

from __future__ import annotations

from google.antigravity import types

from agent_runtime.workflow import trace_client


class _Call:
    def __init__(self, name, args=None):
        self.name = name
        self.args = args or {}


class _Result:
    def __init__(self, name, result=""):
        self.name = name
        self.result = result


def test_tool_call_event_maps_normal_tool():
    ev = trace_client._tool_call_event(_Call("search_web", {"q": "NVDA"}))
    assert ev.kind == "tool_call"
    assert ev.name == "search_web"


def test_tool_call_event_maps_subagent_start():
    ev = trace_client._tool_call_event(
        _Call(
            types.BuiltinTools.START_SUBAGENT.value, {"name": "news_sentiment_analyst"}
        )
    )
    assert ev.kind == "subagent_start"
    assert ev.name == "news_sentiment_analyst"


def test_tool_result_event_maps_subagent_end():
    ev = trace_client._tool_result_event(
        _Result(types.BuiltinTools.START_SUBAGENT.value, "bullish")
    )
    assert ev.kind == "subagent_end"


def test_tool_result_event_maps_tool_result():
    ev = trace_client._tool_result_event(_Result("search_web", "some results"))
    assert ev.kind == "tool_result"
    assert ev.name == "search_web"


async def test_emit_is_noop_when_unconfigured(monkeypatch):
    # No collector/job id -> emit returns without creating an HTTP client.
    monkeypatch.setattr(trace_client, "_COLLECTOR", "")
    monkeypatch.setattr(trace_client, "_JOB_ID", "")
    await trace_client.emit(trace_client.TraceEvent(kind="text", text="hi"))


def test_trace_hooks_registered():
    assert len(trace_client.TRACE_HOOKS) == 2
