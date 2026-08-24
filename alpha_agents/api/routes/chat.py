"""Chat endpoint -- single entry point for all frontend communication."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from alpha_agents.api.deps import agent
from alpha_agents.api.schemas import ChatRequest, ChatResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    try:
        result = agent.chat(request.session_id, request.message)
        return ChatResponse(
            session_id=request.session_id,
            message=result.message,
            data=result.data,
        )
    except Exception as e:
        logger.exception("Chat request failed")
        raise HTTPException(status_code=500, detail=str(e))
