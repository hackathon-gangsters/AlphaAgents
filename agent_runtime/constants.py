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

# --- Default values ---
DEFAULT_REDIS_URL = "redis://localhost:6379/0"
DEFAULT_SKILLS_DIR = "/app/skills"

# --- Vertex AI backend for the Google Antigravity SDK ---
# When GOOGLE_GENAI_USE_VERTEXAI is truthy, the SDK routes model calls through
# Vertex AI (Standard mode) using Application Default Credentials instead of a
# GEMINI_API_KEY. project/location come from the env vars below.
ENV_USE_VERTEX = "GOOGLE_GENAI_USE_VERTEXAI"
ENV_GCP_PROJECT = "GOOGLE_CLOUD_PROJECT"
ENV_GCP_LOCATION = "GOOGLE_CLOUD_LOCATION"
ENV_GOOGLE_APP_CREDS = "GOOGLE_APPLICATION_CREDENTIALS"
ENV_VERTEX_MODEL = "VERTEX_MODEL"
DEFAULT_GCP_LOCATION = "us-central1"
DEFAULT_VERTEX_MODEL = "gemini-2.5-flash"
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
ENV_YFINANCE_TIMEOUT = "YFINANCE_TIMEOUT_SECONDS"
ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS = "VALIDATION_ACQUISITION_MAX_ATTEMPTS"

DEFAULT_WORKFLOW_IMAGE = "alphaagent-workflow:latest"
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


# --- Event Detector ---------------------------------------------------------
# The detector is a second producer of EVENT_JOB_SUBMITTED's sibling event.  It
# watches market conditions and the public record, and emits one
# ``market/event.detected`` event per change it decides is material.  The router
# (``detector/router.py``) is the only consumer: it turns one detected event into
# an ordinary ``JobSpec`` and submits it through the same seam ``POST /jobs``
# uses, so nothing downstream can tell a detector-born job from a typed one.
EVENT_MARKET_DETECTED = "market/event.detected"
# Operator-triggered scan ("run the detector right now"), sent by POST /detector/scan.
EVENT_DETECTOR_SCAN_REQUESTED = "detector/scan.requested"

# Scan names — the fn_id suffix, the manual-scan selector, and the cursor
# namespace all key off these.
SCAN_PRICE_VOLUME = "price_volume"
SCAN_EARNINGS = "earnings"
SCAN_FILINGS = "filings"
SCAN_ALL = "all"
DETECTOR_SCANS: tuple[str, ...] = (SCAN_PRICE_VOLUME, SCAN_EARNINGS, SCAN_FILINGS)

# --- Detector environment variable names ---
ENV_DETECTOR_ENABLED = "DETECTOR_ENABLED"
ENV_DETECTOR_WATCHLIST = "DETECTOR_WATCHLIST"
ENV_DETECTOR_CRON_PRICE_VOLUME = "DETECTOR_CRON_PRICE_VOLUME"
ENV_DETECTOR_CRON_EARNINGS = "DETECTOR_CRON_EARNINGS"
ENV_DETECTOR_CRON_FILINGS = "DETECTOR_CRON_FILINGS"
ENV_DETECTOR_PRICE_SIGMA = "DETECTOR_PRICE_SIGMA"
ENV_DETECTOR_PRICE_FLOOR_PCT = "DETECTOR_PRICE_FLOOR_PCT"
ENV_DETECTOR_VOLUME_RATIO = "DETECTOR_VOLUME_RATIO"
ENV_DETECTOR_VOLUME_FLOOR = "DETECTOR_VOLUME_FLOOR"
ENV_DETECTOR_LOOKBACK_SESSIONS = "DETECTOR_LOOKBACK_SESSIONS"
ENV_DETECTOR_FILING_FORMS = "DETECTOR_FILING_FORMS"
ENV_SEC_USER_AGENT = "SEC_USER_AGENT"

# --- Detector defaults ---
# Disabled by default: enabling the detector starts automatic, unattended
# scanning, so it must always be a deliberate act.
DEFAULT_DETECTOR_ENABLED = False
DEFAULT_DETECTOR_WATCHLIST = "/app/config/watchlist.yaml"
# 21:30 UTC on weekdays ~= 17:30 ET, comfortably after the US close.
DEFAULT_DETECTOR_CRON_PRICE_VOLUME = "30 21 * * 1-5"
DEFAULT_DETECTOR_CRON_EARNINGS = "0 * * * *"
DEFAULT_DETECTOR_CRON_FILINGS = "*/15 * * * *"
DEFAULT_DETECTOR_PRICE_SIGMA = 3.0
DEFAULT_DETECTOR_PRICE_FLOOR_PCT = 2.0
DEFAULT_DETECTOR_VOLUME_RATIO = 3.0
DEFAULT_DETECTOR_VOLUME_FLOOR = 100_000
DEFAULT_DETECTOR_LOOKBACK_SESSIONS = 20
DEFAULT_DETECTOR_FILING_FORMS = "8-K,10-Q,10-K"

# --- Detector Redis keys ---
# Cursors are watermarks, not history: one small JSON blob per detector+symbol.
DETECTOR_CURSOR_PREFIX = "alphaagent:runtime:detector:cursor:"
# Fired-event keys are the last-resort dedup layer behind Inngest's own event
# idempotency; they carry a TTL so the space cannot grow without bound.
DETECTOR_FIRED_PREFIX = "alphaagent:runtime:detector:fired:"
DETECTOR_ENABLED_KEY = "alphaagent:runtime:detector:enabled"
DETECTOR_EVENTS_KEY = "alphaagent:runtime:detector:events"
DETECTOR_ROUTINGS_KEY = "alphaagent:runtime:detector:routings"
DETECTOR_FIRED_TTL_SECONDS = 7 * 86_400  # 7d
DETECTOR_EVENTS_MAXLEN = 200  # recent detections retained for the status API


def detector_cursor_key(detector: str, symbol: str) -> str:
    return f"{DETECTOR_CURSOR_PREFIX}{detector}:{symbol.upper()}"


def detector_fired_key(event_id: str) -> str:
    return f"{DETECTOR_FIRED_PREFIX}{event_id}"


# --- Event Detector: routing -------------------------------------------------
# Routing is switched separately from detection.  Detection is cheap — one Redis
# write and one event — while every routed job runs a full campaign, so the two
# must be able to be on and off independently.
ENV_ROUTER_ENABLED = "ROUTER_ENABLED"
ENV_ROUTER_MIN_SEVERITY = "ROUTER_MIN_SEVERITY"
ENV_ROUTER_MAX_JOBS_PER_DAY = "ROUTER_MAX_JOBS_PER_DAY"
ENV_ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY = "ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY"

DEFAULT_ROUTER_ENABLED = False
# 0.0 routes everything the detector deemed material.  The detector thresholds
# are the materiality filter; raising this is the first dial to turn if the
# campaign cost bites.
DEFAULT_ROUTER_MIN_SEVERITY = 0.0
DEFAULT_ROUTER_MAX_JOBS_PER_DAY = 20
# One campaign per symbol per day.  This is also what coalesces a price move and
# a volume spike on the same session: they are one market event, not two.
DEFAULT_ROUTER_MAX_JOBS_PER_SYMBOL_PER_DAY = 1

ROUTING_ENABLED_KEY = "alphaagent:runtime:detector:routing_enabled"
ROUTED_SYMBOL_PREFIX = "alphaagent:runtime:detector:routed:"
ROUTED_DAY_PREFIX = "alphaagent:runtime:detector:routed_day:"
# Two days, so a counter outlives the day it caps without accumulating.
ROUTED_COUNTER_TTL_SECONDS = 2 * 86_400

# Session id assigned to detector-born jobs, so they are greppable in job logs.
DETECTOR_SESSION_PREFIX = "event-detector"


def routed_symbol_key(symbol: str, day: str) -> str:
    return f"{ROUTED_SYMBOL_PREFIX}{symbol.upper()}:{day}"


def routed_day_key(day: str) -> str:
    return f"{ROUTED_DAY_PREFIX}{day}"
