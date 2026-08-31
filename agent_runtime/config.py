"""Environment-driven configuration for the agent runtime service.

Mirrors the env-var pattern of ``alpha_agents/config.py`` but is fully independent
so the runtime can run as its own service/container.  The active queue/store
backend is chosen via the ``RuntimeBackend`` enum, which fails fast on an
invalid ``RUNTIME_BACKEND`` value.
"""

from __future__ import annotations

import os
from enum import Enum

from dotenv import load_dotenv

from agent_runtime.constants import (
    DEFAULT_DIRECT_AGENT_TIMEOUT_SECONDS,
    DEFAULT_GCP_LOCATION,
    DEFAULT_REDIS_URL,
    DEFAULT_SANDBOX_CONCURRENCY,
    DEFAULT_SANDBOX_TIMEOUT_SECONDS,
    DEFAULT_SKILLS_DIR,
    DEFAULT_STRATEGY_EXECUTION_TIMEOUT_SECONDS,
    DEFAULT_SYMBOLS_CSV,
    DEFAULT_VALIDATION_ACQUISITION_MAX_ATTEMPTS,
    DEFAULT_VERTEX_MODEL,
    DEFAULT_WORKFLOW_IMAGE,
    DEFAULT_YFINANCE_TIMEOUT_SECONDS,
    ENV_AGENT_BACKEND,
    ENV_DIRECT_AGENT_TIMEOUT,
    ENV_GCP_LOCATION,
    ENV_GCP_PROJECT,
    ENV_GOOGLE_APP_CREDS,
    ENV_INNGEST_BASE_URL,
    ENV_INNGEST_DEV,
    ENV_INNGEST_EVENT_KEY,
    ENV_INNGEST_SIGNING_KEY,
    ENV_REDIS_URL,
    ENV_RUNTIME_BACKEND,
    ENV_SANDBOX_CONCURRENCY,
    ENV_SANDBOX_TIMEOUT,
    ENV_SKILLS_DIR,
    ENV_STRATEGY_EXECUTION_TIMEOUT,
    ENV_SYMBOLS_CSV,
    ENV_TRACE_COLLECTOR_URL,
    ENV_USE_VERTEX,
    ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS,
    ENV_VERTEX_MODEL,
    ENV_WORKFLOW_IMAGE,
    ENV_WORKFLOW_NETWORK,
    ENV_YFINANCE_TIMEOUT,
    SECRET_KEYS,
)

load_dotenv()


class RuntimeBackend(str, Enum):
    """Selectable queue/store backends."""

    MEMORY = "memory"
    REDIS = "redis"


class AgentBackend(str, Enum):
    """Selectable agent-execution SDK backends.

    ``antigravity`` runs Gemini models through the Google Antigravity SDK;
    ``openai`` runs other (K2) models through the OpenAI SDK (``langchain-openai``).
    """

    ANTIGRAVITY = "antigravity"
    OPENAI = "openai"


# Backend selection — invalid values raise ValueError at import time.
RUNTIME_BACKEND: RuntimeBackend = RuntimeBackend(
    os.getenv(ENV_RUNTIME_BACKEND, RuntimeBackend.MEMORY.value)
)

# Agent-execution backend — invalid values raise ValueError at import time.
AGENT_BACKEND: AgentBackend = AgentBackend(
    os.getenv(ENV_AGENT_BACKEND, AgentBackend.ANTIGRAVITY.value)
)

# OpenAI-compatible model config (used when AGENT_BACKEND is OPENAI). Generic on
# purpose — any OpenAI-compatible model/endpoint can be plugged in here, not just
# one provider. Only AGENT_API_KEY / AGENT_MODEL typically need setting.
AGENT_API_KEY: str = os.getenv("AGENT_API_KEY", "")
AGENT_BASE_URL: str = os.getenv("AGENT_BASE_URL", "https://api.k2think.ai/v1")
AGENT_MODEL: str = os.getenv("AGENT_MODEL", "")
AGENT_TIMEOUT: int = int(os.getenv("AGENT_TIMEOUT", "60"))

# Redis connection (used when RUNTIME_BACKEND is REDIS, and for the trace stream).
REDIS_URL: str = os.getenv(ENV_REDIS_URL, DEFAULT_REDIS_URL)

# CORS origins for the admin panel (browser calling the runtime API).
_cors = os.getenv("CORS_ORIGINS", "")
CORS_ORIGINS: list[str] = [o.strip() for o in _cors.split(",") if o.strip()] or [
    "http://localhost",  # containerized frontend (docker compose, port 80)
    "http://localhost:5173",  # vite dev
    "http://localhost:3000",
]

# Trace collector URL the sandbox posts activity to (forwarded into the child).
TRACE_COLLECTOR_URL: str = os.getenv(ENV_TRACE_COLLECTOR_URL, "")

# Skills folder — bind-mounted into runtime containers at /app/skills.
SKILLS_DIR: str = os.getenv(ENV_SKILLS_DIR, DEFAULT_SKILLS_DIR)

# Symbol universe CSV — bind-mounted into runtime containers at /app/metadata.
SYMBOLS_CSV: str = os.getenv(ENV_SYMBOLS_CSV, DEFAULT_SYMBOLS_CSV)

# --- Vertex AI backend for the Google Antigravity SDK ---
USE_VERTEX: bool = os.getenv(ENV_USE_VERTEX, "").lower() in ("1", "true", "yes")
GCP_PROJECT: str | None = os.getenv(ENV_GCP_PROJECT) or None
GCP_LOCATION: str = os.getenv(ENV_GCP_LOCATION, DEFAULT_GCP_LOCATION)
# Model id for Vertex.
VERTEX_MODEL: str = os.getenv(ENV_VERTEX_MODEL, DEFAULT_VERTEX_MODEL)
# Host path to a service-account key (ADC) bind-mounted
GCP_CREDENTIALS_FILE: str | None = os.getenv(ENV_GOOGLE_APP_CREDS) or None

# Inngest (self-hosted execution engine). INNGEST_DEV=1 -> dev/self-host mode.
INNGEST_DEV: bool = os.getenv(ENV_INNGEST_DEV, "1") == "1"
INNGEST_BASE_URL: str | None = os.getenv(ENV_INNGEST_BASE_URL) or None
INNGEST_EVENT_KEY: str | None = os.getenv(ENV_INNGEST_EVENT_KEY) or None
INNGEST_SIGNING_KEY: str | None = os.getenv(ENV_INNGEST_SIGNING_KEY) or None

# Per-job Docker sandbox. The Docker endpoint itself comes from the standard
# DOCKER_HOST env var (read by docker.from_env()).
WORKFLOW_IMAGE: str = os.getenv(ENV_WORKFLOW_IMAGE, DEFAULT_WORKFLOW_IMAGE)
WORKFLOW_NETWORK: str | None = os.getenv(ENV_WORKFLOW_NETWORK) or None
SANDBOX_TIMEOUT_SECONDS: int = int(
    os.getenv(ENV_SANDBOX_TIMEOUT, str(DEFAULT_SANDBOX_TIMEOUT_SECONDS))
)
SANDBOX_CONCURRENCY: int = int(
    os.getenv(ENV_SANDBOX_CONCURRENCY, str(DEFAULT_SANDBOX_CONCURRENCY))
)
DIRECT_AGENT_TIMEOUT_SECONDS: float = float(
    os.getenv(
        ENV_DIRECT_AGENT_TIMEOUT,
        str(DEFAULT_DIRECT_AGENT_TIMEOUT_SECONDS),
    )
)

# Strategy execution and Yahoo Finance are runtime boundaries. Keep their
# timeout/retry controls outside the frozen experiment specification so a
# planner cannot tune operational behavior after seeing results. These values
# are passed to the child sandbox by ``run_in_sandbox``.
STRATEGY_EXECUTION_TIMEOUT_SECONDS: float = float(
    os.getenv(
        ENV_STRATEGY_EXECUTION_TIMEOUT,
        str(DEFAULT_STRATEGY_EXECUTION_TIMEOUT_SECONDS),
    )
)
YFINANCE_TIMEOUT_SECONDS: float = float(
    os.getenv(ENV_YFINANCE_TIMEOUT, str(DEFAULT_YFINANCE_TIMEOUT_SECONDS))
)
VALIDATION_ACQUISITION_MAX_ATTEMPTS: int = int(
    os.getenv(
        ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS,
        str(DEFAULT_VALIDATION_ACQUISITION_MAX_ATTEMPTS),
    )
)
if STRATEGY_EXECUTION_TIMEOUT_SECONDS <= 0:
    raise ValueError(f"{ENV_STRATEGY_EXECUTION_TIMEOUT} must be greater than zero")
if DIRECT_AGENT_TIMEOUT_SECONDS <= 0:
    raise ValueError(f"{ENV_DIRECT_AGENT_TIMEOUT} must be greater than zero")
if YFINANCE_TIMEOUT_SECONDS <= 0:
    raise ValueError(f"{ENV_YFINANCE_TIMEOUT} must be greater than zero")
if VALIDATION_ACQUISITION_MAX_ATTEMPTS < 1:
    raise ValueError(f"{ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS} must be at least one")


def worker_secrets() -> dict[str, str]:
    """Collect the secrets present in the environment to inject into a workflow.

    Only keys in ``SECRET_KEYS`` that are actually set are returned, so the
    placeholder workflow can report what is available without leaking values.
    """
    return {k: os.environ[k] for k in SECRET_KEYS if k in os.environ}
