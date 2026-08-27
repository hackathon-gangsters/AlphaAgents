"""Centralized constants for the agent runtime service.

Single source of truth for environment-variable names, their default values,
forwarded secret keys, and Redis key names — so no raw strings are scattered
across ``config.py`` or the store.
"""

from __future__ import annotations

# --- Environment variable names ---
ENV_RUNTIME_BACKEND = "RUNTIME_BACKEND"
ENV_REDIS_URL = "REDIS_URL"
ENV_SKILLS_DIR = "RUNTIME_SKILLS_DIR"

# --- Default values ---
DEFAULT_REDIS_URL = "redis://localhost:6379/0"
DEFAULT_SKILLS_DIR = "/app/skills"

# --- Secret env-var names forwarded into workflows ---
SECRET_KEYS: tuple[str, ...] = (
    "K2_API_KEY",
    "K2_BASE_URL",
    "K2_MODEL",
    "GEMINI_API_KEY",  # Google Antigravity SDK auth
)

# --- Inngest ---
INNGEST_APP_ID = "k2-agent-runtime"
EVENT_JOB_SUBMITTED = "agent/job.submitted"

ENV_INNGEST_DEV = "INNGEST_DEV"
ENV_INNGEST_BASE_URL = "INNGEST_BASE_URL"
ENV_INNGEST_EVENT_KEY = "INNGEST_EVENT_KEY"
ENV_INNGEST_SIGNING_KEY = "INNGEST_SIGNING_KEY"

# --- Redis key names / TTLs (JobStore) ---
REDIS_JOB_PREFIX = "k2:runtime:record:"
REDIS_JOB_TTL_SECONDS = 86_400  # 24h

# --- Trace stream (one Redis Stream per job: XADD / XRANGE / XREAD BLOCK) ---
TRACE_STREAM_PREFIX = "k2:runtime:trace:"
TRACE_MAXLEN = 5_000  # cap events per job (approximate)
TRACE_TTL_SECONDS = 86_400  # 24h

# --- Trace collector env (child -> runtime-api) ---
ENV_JOB_ID = "K2_JOB_ID"
ENV_TRACE_COLLECTOR_URL = "TRACE_COLLECTOR_URL"


def trace_stream_key(job_id: str) -> str:
    return f"{TRACE_STREAM_PREFIX}{job_id}"


# --- Per-job Docker sandbox ---
ENV_WORKFLOW_IMAGE = "WORKFLOW_IMAGE"
ENV_WORKFLOW_NETWORK = "WORKFLOW_NETWORK"
ENV_SANDBOX_TIMEOUT = "SANDBOX_TIMEOUT_SECONDS"
ENV_SANDBOX_CONCURRENCY = "SANDBOX_CONCURRENCY"
ENV_YFINANCE_TIMEOUT = "YFINANCE_TIMEOUT_SECONDS"
ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS = "VALIDATION_ACQUISITION_MAX_ATTEMPTS"

DEFAULT_WORKFLOW_IMAGE = "k2-workflow:latest"
DEFAULT_SANDBOX_TIMEOUT_SECONDS = 600
DEFAULT_SANDBOX_CONCURRENCY = 3
# These are adapter/runtime controls, rather than planner-controlled research
# inputs.  They are forwarded explicitly into each per-job workflow container.
DEFAULT_YFINANCE_TIMEOUT_SECONDS = 20.0
DEFAULT_VALIDATION_ACQUISITION_MAX_ATTEMPTS = 3

# The child receives its job as JSON on this env var and emits the result as a
# single base64 line prefixed with the marker (option a: no store access).
ENV_JOB_INPUT = "K2_JOB_INPUT"
SANDBOX_RESULT_PREFIX = "K2_RESULT::"
