"""Tests for the neutral (SDK-agnostic) trace client."""

from __future__ import annotations

import json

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


async def test_actor_scope_labels_default_trace_events(monkeypatch):
    posted: list[dict] = []

    class _Response:
        status_code = 204

    class _Client:
        async def post(self, _url, *, content, headers):
            del headers
            posted.append(json.loads(content))
            return _Response()

    monkeypatch.setattr(trace_client, "_COLLECTOR", "http://runtime")
    monkeypatch.setattr(trace_client, "_JOB_ID", "job-1")
    monkeypatch.setattr(trace_client, "_client", _Client())

    with trace_client.actor_scope("news_analyst"):
        await trace_client.emit(trace_client.TraceEvent(kind="tool_call", name="get_news"))

    assert posted[0]["actor"] == "news_analyst"


async def test_actor_scope_preserves_explicit_trace_actor(monkeypatch):
    posted: list[dict] = []

    class _Response:
        status_code = 204

    class _Client:
        async def post(self, _url, *, content, headers):
            del headers
            posted.append(json.loads(content))
            return _Response()

    monkeypatch.setattr(trace_client, "_COLLECTOR", "http://runtime")
    monkeypatch.setattr(trace_client, "_JOB_ID", "job-1")
    monkeypatch.setattr(trace_client, "_client", _Client())

    with trace_client.actor_scope("news_analyst"):
        await trace_client.emit(
            trace_client.TraceEvent(
                kind="workflow_stage",
                actor="analyst_orchestrator",
                name="analyst_selection",
            )
        )

    assert posted[0]["actor"] == "analyst_orchestrator"


async def test_attempt_and_execution_scopes_label_trace_events(monkeypatch):
    posted: list[dict] = []

    class _Response:
        status_code = 204

    class _Client:
        async def post(self, _url, *, content, headers):
            del headers
            posted.append(json.loads(content))
            return _Response()

    monkeypatch.setattr(trace_client, "_COLLECTOR", "http://runtime")
    monkeypatch.setattr(trace_client, "_JOB_ID", "job-1")
    monkeypatch.setattr(trace_client, "_client", _Client())

    with (
        trace_client.actor_scope("thesis_researcher"),
        trace_client.attempt_scope(2),
        trace_client.execution_scope("candidate-base"),
    ):
        await trace_client.emit(trace_client.TraceEvent(kind="text", text="partial"))

    assert posted[0]["actor"] == "thesis_researcher"
    assert posted[0]["attempt"] == 2
    assert posted[0]["execution_id"] == "candidate-base"


def test_trace_client_has_no_sdk_import():
    # The neutral client must not pull in any agent SDK.
    import sys

    trace_mod = sys.modules["agent_runtime.workflow.trace_client"]
    assert not hasattr(trace_mod, "hooks")
    assert not hasattr(trace_mod, "types")
