"""FastAPI application factory."""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from alpha_agents.api.routes import chat, chat_ws, health, run_analysis, run_strategy

logging.basicConfig(level=logging.INFO)

_default_origins = ["http://localhost:5173", "http://localhost:3000"]
_origins = os.getenv("CORS_ORIGINS", "")
ALLOWED_ORIGINS = [
    o.strip() for o in _origins.split(",") if o.strip()
] or _default_origins

app = FastAPI(title="Alpha Agents API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat.router, prefix="/api")
app.include_router(chat_ws.router, prefix="/api")
app.include_router(health.router, prefix="/api")
app.include_router(run_strategy.router, prefix="/api")
app.include_router(run_analysis.router, prefix="/api")
