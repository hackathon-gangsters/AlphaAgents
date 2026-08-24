"""Shared API dependencies.

Builds the single ``Backend`` (job store), the shared Inngest client, and a
dedicated async Redis client for the trace stream (used by the collector +
SSE endpoints).  Mirrors the ``alpha_agents/api/deps.py`` singleton pattern.
"""

import redis.asyncio as aioredis

from agent_runtime.backend import Backend, build_backend
from agent_runtime.config import REDIS_URL
from agent_runtime.inngest_client import inngest_client

backend: Backend = build_backend()

# Async Redis client for trace-event streams (XADD / XRANGE / XREAD).
trace_redis = aioredis.from_url(REDIS_URL)

__all__ = ["backend", "inngest_client", "trace_redis"]
