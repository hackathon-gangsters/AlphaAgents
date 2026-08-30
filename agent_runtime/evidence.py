"""Evidence Store — per-job evidence records in a Redis hash (async).

One hash per job (``alphaagent:runtime:evidence:{job_id}``) whose fields are
``evidence_id`` and whose values are ``EvidenceRecord`` JSON.  ``save``/``save_all``
HSET (and refresh the TTL); ``get`` HGETs one record by id; ``get_all`` HGETALLs
the whole set.  This is the durable, independently-addressable store the analyst
pipeline writes to via the runtime-api collector (the sandbox has no Redis
access, so records are streamed to the collector first).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from agent_runtime.constants import EVIDENCE_TTL_SECONDS, evidence_key
from agent_runtime.workflow.analyst.schema import EvidenceRecord

if TYPE_CHECKING:
    from redis.asyncio import Redis


class EvidenceStore:
    """Owns the Redis client, key scoping, and TTL for a job's evidence."""

    def __init__(self, client: Redis, ttl_seconds: int = EVIDENCE_TTL_SECONDS) -> None:
        self._r = client
        self._ttl = ttl_seconds

    def _key(self, job_id: str) -> str:
        return evidence_key(job_id)

    async def save(self, job_id: str, record: EvidenceRecord) -> None:
        """HSET one evidence record (field=evidence_id) and refresh the TTL."""
        key = self._key(job_id)
        await self._r.hset(key, record.evidence_id, record.model_dump_json())
        await self._r.expire(key, self._ttl)

    async def save_all(self, job_id: str, records: Iterable[EvidenceRecord]) -> None:
        """HSET many records in one round-trip and refresh the TTL (no-op if empty)."""
        mapping = {r.evidence_id: r.model_dump_json() for r in records}
        if not mapping:
            return
        key = self._key(job_id)
        await self._r.hset(key, mapping=mapping)
        await self._r.expire(key, self._ttl)

    async def get(self, job_id: str, evidence_id: str) -> EvidenceRecord | None:
        """HGET one evidence record by id, or ``None`` if unknown/expired."""
        raw = await self._r.hget(self._key(job_id), evidence_id)
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode()
        return EvidenceRecord.model_validate_json(raw)

    async def get_all(self, job_id: str) -> list[EvidenceRecord]:
        """HGETALL every evidence record for a job, id-sorted."""
        entries = await self._r.hgetall(self._key(job_id))
        records: list[EvidenceRecord] = []
        for raw in entries.values():
            if isinstance(raw, bytes):
                raw = raw.decode()
            records.append(EvidenceRecord.model_validate_json(raw))
        records.sort(key=lambda r: r.evidence_id)
        return records
