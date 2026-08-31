"""Shared API dependencies.

Builds the single ``Backend`` (job store), the shared Inngest client, and a
dedicated async Redis client for the trace stream (used by the collector +
SSE endpoints).  Mirrors the ``alpha_agents/api/deps.py`` singleton pattern.
"""

import redis.asyncio as aioredis

from agent_runtime.backend import Backend, build_backend
from agent_runtime.config import REDIS_URL
from agent_runtime.evidence import EvidenceStore
from agent_runtime.inngest_client import inngest_client
from agent_runtime.trace import TraceStore
from agent_runtime.watchlist import WatchlistStore

backend: Backend = build_backend()

# Async Redis client for trace-event streams (XADD / XRANGE / XREAD).
trace_redis = aioredis.from_url(REDIS_URL)


def trace_store() -> TraceStore:
    """A TraceStore bound to the current ``trace_redis`` client"""
    return TraceStore(trace_redis)


def evidence_store() -> EvidenceStore:
    """An EvidenceStore bound to the current ``trace_redis`` client"""
    return EvidenceStore(trace_redis)


def watchlist_store() -> WatchlistStore:
    """A WatchlistStore bound to the current ``trace_redis`` client"""
    return WatchlistStore(trace_redis)


__all__ = [
    "backend",
    "inngest_client",
    "trace_redis",
    "trace_store",
    "evidence_store",
    "watchlist_store",
]
