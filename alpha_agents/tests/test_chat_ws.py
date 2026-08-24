"""Tests for the WebSocket /api/chat/ws endpoint."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

import alpha_agents.api.routes.chat_ws as chat_ws_module
from alpha_agents.api.app import app
from alpha_agents.api.schemas import StreamEvent, StreamEventType

client = TestClient(app)


def _patch_stream(monkeypatch, *events: StreamEvent):
    """Patch agent.chat_stream to yield the given events."""

    async def _fake_chat_stream(session_id: str, message: str):
        for event in events:
            yield event

    monkeypatch.setattr(chat_ws_module.agent, "chat_stream", _fake_chat_stream)


def test_ws_connect_and_receive_events(monkeypatch):
    _patch_stream(
        monkeypatch,
        StreamEvent(type=StreamEventType.INTENT, payload="general"),
        StreamEvent(type=StreamEventType.TEXT_DELTA, payload="Hi!"),
        StreamEvent(type=StreamEventType.DONE, payload="Hi!"),
    )

    with client.websocket_connect("/api/chat/ws") as ws:
        ws.send_json({"type": "chat", "session_id": "s1", "message": "hello"})
        first = ws.receive_json()
        assert first["type"] == "intent"
        assert first["payload"] == "general"

        second = ws.receive_json()
        assert second["type"] == "text_delta"

        third = ws.receive_json()
        assert third["type"] == "done"
        assert third["payload"] == "Hi!"


def test_ws_receives_all_event_types(monkeypatch):
    all_events = [
        StreamEvent(type=StreamEventType.INTENT, payload="backtest"),
        StreamEvent(
            type=StreamEventType.TIMELINE,
            payload=json.dumps({"label": "Classify", "content": "backtest"}),
        ),
        StreamEvent(
            type=StreamEventType.TOOL_START,
            payload=json.dumps({"tool": "run_backtest", "args": {}}),
        ),
        StreamEvent(
            type=StreamEventType.TOOL_END,
            payload=json.dumps({"tool": "run_backtest", "summary": "ok"}),
        ),
        StreamEvent(type=StreamEventType.TEXT_DELTA, payload="Done."),
        StreamEvent(
            type=StreamEventType.ARTIFACT,
            payload=json.dumps({"type": "backtest", "payload": {}}),
        ),
        StreamEvent(type=StreamEventType.DONE, payload="Done."),
    ]

    _patch_stream(monkeypatch, *all_events)

    with client.websocket_connect("/api/chat/ws") as ws:
        ws.send_json({"type": "chat", "session_id": "s1", "message": "go"})
        received = [ws.receive_json() for _ in range(len(all_events))]

    received_types = [r["type"] for r in received]
    expected_types = [e.type.value for e in all_events]
    assert received_types == expected_types


def test_ws_error_event_on_failure(monkeypatch):
    _patch_stream(
        monkeypatch,
        StreamEvent(type=StreamEventType.ERROR, payload="LLM timed out"),
    )

    with client.websocket_connect("/api/chat/ws") as ws:
        ws.send_json({"type": "chat", "session_id": "s1", "message": "fail"})
        data = ws.receive_json()
        assert data["type"] == "error"
        assert "timed out" in data["payload"]


def test_ws_ignores_unknown_message_type(monkeypatch):
    _patch_stream(
        monkeypatch,
        StreamEvent(type=StreamEventType.DONE, payload="ok"),
    )

    with client.websocket_connect("/api/chat/ws") as ws:
        ws.send_json({"type": "unknown_action", "data": "something"})
        ws.send_json({"type": "chat", "session_id": "s1", "message": "hi"})
        data = ws.receive_json()
        assert data["type"] == "done"
