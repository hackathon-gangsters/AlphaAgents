"""Tests for the neutral (SDK-agnostic) trace client."""

from __future__ import annotations

from agent_runtime.workflow import trace_client


async def test_emit_is_noop_when_unconfigured(monkeypatch):
    # No collector/job id -> emit returns without creating an HTTP client.
    monkeypatch.setattr(trace_client, "_COLLECTOR", "")
    monkeypatch.setattr(trace_client, "_JOB_ID", "")
    await trace_client.emit(trace_client.TraceEvent(kind="text", text="hi"))
    assert trace_client._client is None


def test_truncate_caps_length():
    assert trace_client.truncate("abcdef", 3) == "abc"
    assert trace_client.truncate({"a": 1}) == "{'a': 1}"


def test_trace_client_has_no_sdk_import():
    # The neutral client must not pull in any agent SDK.
    import sys

    trace_mod = sys.modules["agent_runtime.workflow.trace_client"]
    assert not hasattr(trace_mod, "hooks")
    assert not hasattr(trace_mod, "types")
