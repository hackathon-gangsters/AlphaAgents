"""Agent runtime HTTP API.

Thin service boundary between the alpha_agents backend and the runtime:

    job_submission  -- POST /jobs, GET /jobs/{id}
    /api/inngest    -- Inngest-served function endpoint (execution)
    /health         -- liveness probe

`POST /jobs` persists a QUEUED record and sends an ``agent/job.submitted``
event; Inngest calls the served ``run_agent_workflow`` function to execute it.
"""

from __future__ import annotations

import logging

import inngest.fast_api
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent_runtime.api.job_submission import router as job_submission_router
from agent_runtime.api.news import router as news_router
from agent_runtime.api.symbols import router as symbols_router
from agent_runtime.api.watchlist import router as watchlist_router
from agent_runtime.config import CORS_ORIGINS
from agent_runtime.inngest_client import inngest_client
from agent_runtime.inngest_function import functions

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="K2 Agent Runtime")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(job_submission_router)
app.include_router(watchlist_router)
app.include_router(symbols_router)
app.include_router(news_router)

# Serve the Inngest functions at /api/inngest (Inngest calls this to execute).
inngest.fast_api.serve(app, inngest_client, functions)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
