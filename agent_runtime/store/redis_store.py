"""Redis-backed job store (async).

Each job is stored as a single JSON blob under ``alphaagent:runtime:record:<id>`` with
a TTL so completed jobs are reaped automatically.  JSON round-trips through the
``JobRecord`` Pydantic model.  Uses the ``redis.asyncio`` client.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from agent_runtime.constants import REDIS_JOB_PREFIX, REDIS_JOB_TTL_SECONDS
from agent_runtime.models import JobRecord
from agent_runtime.store.base import JobStore

if TYPE_CHECKING:
    from redis.asyncio import Redis

logger = logging.getLogger(__name__)


class RedisJobStore(JobStore):
    def __init__(
        self,
        client: Redis,
        ttl_seconds: int = REDIS_JOB_TTL_SECONDS,
        prefix: str = REDIS_JOB_PREFIX,
    ) -> None:
        self._r = client
        self._ttl = ttl_seconds
        self._prefix = prefix

    def make_key(self, job_id: str) -> str:
        return f"{self._prefix}{job_id}"

    async def create(self, record: JobRecord) -> None:
        await self.save(record)

    async def get(self, job_id: str) -> JobRecord | None:
        raw = await self._r.get(self.make_key(job_id))
        if raw is None:
            return None
        return JobRecord.model_validate_json(raw)

    async def save(self, record: JobRecord) -> None:
        record.touch()
        await self._r.set(
            self.make_key(record.job_id),
            record.model_dump_json(),
            ex=self._ttl,
        )

    async def list(self, limit: int = 50) -> list[JobRecord]:
        keys = [k async for k in self._r.scan_iter(match=f"{self._prefix}*", count=200)]
        if not keys:
            return []
        raws = await self._r.mget(keys)
        records: list[JobRecord] = []
        for raw in raws:
            if not raw:
                continue
            try:
                records.append(JobRecord.model_validate_json(raw))
            except Exception as exc:  # noqa: BLE001 - skip stale/incompatible records
                logger.warning("skipping unparseable job record: %s", exc)
        records.sort(key=lambda rec: rec.created_at, reverse=True)
        return records[:limit]
