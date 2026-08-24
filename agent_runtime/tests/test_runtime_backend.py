"""Tests for the store-only Backend wrapper."""

from __future__ import annotations

import fakeredis

from agent_runtime.backend import MemoryBackend, RedisBackend, build_backend
from agent_runtime.config import RuntimeBackend
from agent_runtime.store import InMemoryJobStore, RedisJobStore


def test_build_backend_memory_builds_inmemory_store():
    b = build_backend(RuntimeBackend.MEMORY)
    assert isinstance(b, MemoryBackend)
    assert isinstance(b.store, InMemoryJobStore)


def test_store_accessor_is_memoized():
    b = MemoryBackend()
    assert b.store is b.store  # cached_property -> same instance


def test_build_backend_redis_returns_redis_store(monkeypatch):
    fake = fakeredis.FakeAsyncRedis()
    monkeypatch.setattr("redis.asyncio.from_url", lambda url: fake)

    b = build_backend(RuntimeBackend.REDIS)
    assert isinstance(b, RedisBackend)
    assert isinstance(b.store, RedisJobStore)
    assert b.store._r is fake
