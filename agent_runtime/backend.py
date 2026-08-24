"""Backend wrapper: encapsulates a backend's job store.

Each backend is a ``Backend`` subclass owning how its ``JobStore`` (and any
client) is built.  Callers depend on one object with a memoized ``.store``
accessor.  Adding a backend later (e.g. Postgres) means adding one subclass
plus one ``build_backend`` branch.

(The queue is gone — Inngest is the queue/orchestrator now; the store remains
the status/result system of record.)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from functools import cached_property

import redis.asyncio as aioredis

from agent_runtime.config import REDIS_URL, RUNTIME_BACKEND, RuntimeBackend
from agent_runtime.store import InMemoryJobStore, JobStore, RedisJobStore


class Backend(ABC):
    """A job store for one runtime backend."""

    @abstractmethod
    def _make_store(self) -> JobStore: ...

    @cached_property
    def store(self) -> JobStore:
        return self._make_store()


class MemoryBackend(Backend):
    def _make_store(self) -> JobStore:
        return InMemoryJobStore()


class RedisBackend(Backend):
    def __init__(self, redis_url: str = REDIS_URL) -> None:
        # Async client; its connection pool is created lazily on first await,
        # binding to the running event loop.
        self._client = aioredis.from_url(redis_url)

    def _make_store(self) -> JobStore:
        return RedisJobStore(self._client)


def build_backend(backend: RuntimeBackend = RUNTIME_BACKEND) -> Backend:
    """Return the configured ``Backend`` wrapper."""
    if backend is RuntimeBackend.REDIS:
        return RedisBackend()
    return MemoryBackend()
