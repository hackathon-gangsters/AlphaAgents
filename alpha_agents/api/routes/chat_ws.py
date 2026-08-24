"""WebSocket endpoint for streaming chat with the LLM."""

from __future__ import annotations

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from alpha_agents.api.deps import agent

logger = logging.getLogger(__name__)

router = APIRouter()


@router.websocket("/chat/ws")
async def chat_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            if data.get("type") != "chat":
                continue
            session_id = data.get("session_id", "")
            message = data.get("message", "")
            async for event in agent.chat_stream(session_id, message):
                await websocket.send_json(event.model_dump())
    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected")
