"""Centralized constants for the agent runtime service.

Single source of truth for environment-variable names, their default values,
forwarded secret keys, and Redis key names — so no raw strings are scattered
across ``config.py`` or the store.
"""

from __future__ import annotations

# --- Environment variable names ---
ENV_RUNTIME_BACKEND = "RUNTIME_BACKEND"
ENV_AGENT_BACKEND = "AGENT_BACKEND"
ENV_REDIS_URL = "REDIS_URL"
ENV_SKILLS_DIR = "RUNTIME_SKILLS_DIR"
ENV_SYMBOLS_CSV = "SYMBOLS_CSV"

# --- Default values ---
DEFAULT_REDIS_URL = "redis://localhost:6379/0"
DEFAULT_SKILLS_DIR = "/app/skills"
# Symbol universe CSV (symbol,name,sector,industry); mounted into the container.
DEFAULT_SYMBOLS_CSV = "/app/metadata/symbols.csv"

# --- Vertex AI backend for the Google Antigravity SDK ---
# When GOOGLE_GENAI_USE_VERTEXAI is truthy, the SDK routes model calls through
# Vertex AI (Standard mode) using Application Default Credentials instead of a
# GEMINI_API_KEY. project/location come from the env vars below.
ENV_USE_VERTEX = "GOOGLE_GENAI_USE_VERTEXAI"
ENV_GCP_PROJECT = "GOOGLE_CLOUD_PROJECT"
ENV_GCP_LOCATION = "GOOGLE_CLOUD_LOCATION"
ENV_GOOGLE_APP_CREDS = "GOOGLE_APPLICATION_CREDENTIALS"
ENV_VERTEX_MODEL = "VERTEX_MODEL"
# Gemini 3.6 Flash is served from global or multi-region endpoints, not a
# single region such as us-central1.
DEFAULT_GCP_LOCATION = "global"
DEFAULT_VERTEX_MODEL = "gemini-3.6-flash"
# Fixed path the host service-account key is bind-mounted to inside each sandbox
# container (the host path in GOOGLE_APPLICATION_CREDENTIALS rarely matches a
# valid path within the container, so we normalize it to this location).
SANDBOX_GCP_CREDS_PATH = "/var/secrets/gcp-adc.json"

# --- Secret env-var names forwarded into workflows ---
SECRET_KEYS: tuple[str, ...] = (
    "AGENT_API_KEY",  # OpenAI-compatible backend auth (any provider)
    "AGENT_BASE_URL",
    "AGENT_MODEL",
    "GEMINI_API_KEY",  # Google Antigravity SDK auth (Gemini Developer API mode)
    "FRED_API_KEY",  # FRED API auth for the Macro Analyst subagent
    ENV_USE_VERTEX,  # Vertex AI backend toggle
    ENV_GCP_PROJECT,  # Vertex AI project id
    ENV_GCP_LOCATION,  # Vertex AI region
    ENV_VERTEX_MODEL,  # Vertex model id override
    ENV_GOOGLE_APP_CREDS,  # service-account key path (ADC) for the sandbox
)

# --- Inngest ---
INNGEST_APP_ID = "alphaagent-runtime"
EVENT_JOB_SUBMITTED = "agent/job.submitted"

ENV_INNGEST_DEV = "INNGEST_DEV"
ENV_INNGEST_BASE_URL = "INNGEST_BASE_URL"
ENV_INNGEST_EVENT_KEY = "INNGEST_EVENT_KEY"
ENV_INNGEST_SIGNING_KEY = "INNGEST_SIGNING_KEY"

# --- Redis key names / TTLs (JobStore) ---
REDIS_JOB_PREFIX = "alphaagent:runtime:record:"
REDIS_JOB_TTL_SECONDS = 86_400  # 24h

# --- Trace stream (one Redis Stream per job: XADD / XRANGE / XREAD BLOCK) ---
TRACE_STREAM_PREFIX = "alphaagent:runtime:trace:"
TRACE_MAXLEN = 5_000  # cap events per job (approximate)
TRACE_TTL_SECONDS = 86_400  # 24h

# --- Evidence store (one Redis Hash per job: HSET field=evidence_id / HGETALL) ---
EVIDENCE_PREFIX = "alphaagent:runtime:evidence:"
EVIDENCE_TTL_SECONDS = 86_400  # 24h

# --- Watchlist (one shared Redis Hash: field=symbol / value=WatchEntry JSON) ---
# Shared, persistent (no TTL): the cron and dashboard read the same list.
WATCHLIST_KEY = "alphaagent:runtime:watchlist"
# Minimum gap between auto-launched analyst runs for a single ticker.
WATCHLIST_COOLDOWN_SECONDS = 6 * 3600  # 6h

# --- Trace collector env (child -> runtime-api) ---
ENV_JOB_ID = "K2_JOB_ID"
ENV_TRACE_COLLECTOR_URL = "TRACE_COLLECTOR_URL"


def trace_stream_key(job_id: str) -> str:
    return f"{TRACE_STREAM_PREFIX}{job_id}"


def evidence_key(job_id: str) -> str:
    return f"{EVIDENCE_PREFIX}{job_id}"


# --- Per-job Docker sandbox ---
ENV_WORKFLOW_IMAGE = "WORKFLOW_IMAGE"
ENV_WORKFLOW_NETWORK = "WORKFLOW_NETWORK"
ENV_SANDBOX_TIMEOUT = "SANDBOX_TIMEOUT_SECONDS"
ENV_SANDBOX_CONCURRENCY = "SANDBOX_CONCURRENCY"
ENV_DIRECT_AGENT_TIMEOUT = "DIRECT_AGENT_TIMEOUT_SECONDS"
ENV_STRATEGY_EXECUTION_TIMEOUT = "STRATEGY_EXECUTION_TIMEOUT_SECONDS"
ENV_YFINANCE_TIMEOUT = "YFINANCE_TIMEOUT_SECONDS"
ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS = "VALIDATION_ACQUISITION_MAX_ATTEMPTS"

DEFAULT_WORKFLOW_IMAGE = "alphaagent-workflow:latest"
DEFAULT_SANDBOX_TIMEOUT_SECONDS = 600
DEFAULT_SANDBOX_CONCURRENCY = 3
# These are adapter/runtime controls, rather than planner-controlled research
# inputs.  They are forwarded explicitly into each per-job workflow container.
DEFAULT_DIRECT_AGENT_TIMEOUT_SECONDS = 180.0
DEFAULT_STRATEGY_EXECUTION_TIMEOUT_SECONDS = 30.0
DEFAULT_YFINANCE_TIMEOUT_SECONDS = 20.0
DEFAULT_VALIDATION_ACQUISITION_MAX_ATTEMPTS = 3

# The child receives its job as JSON on this env var and emits the result as a
# single base64 line prefixed with the marker (option a: no store access).
ENV_JOB_INPUT = "K2_JOB_INPUT"
SANDBOX_RESULT_PREFIX = "K2_RESULT::"
