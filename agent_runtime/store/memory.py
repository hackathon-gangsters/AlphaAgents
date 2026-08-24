"""In-memory job store.

Async to match the ``JobStore`` interface.  It is only accessed from the event
loop (no thread offloading), so plain dict ops are safe without a lock.  Records
are deep-copied in and out so callers can't mutate stored state by reference.
"""

from __future__ import annotations

from agent_runtime.models import JobRecord
from agent_runtime.store.base import JobStore


class InMemoryJobStore(JobStore):
    def __init__(self) -> None:
        self._records: dict[str, JobRecord] = {}

    async def create(self, record: JobRecord) -> None:
        await self.save(record)

    async def get(self, job_id: str) -> JobRecord | None:
        rec = self._records.get(job_id)
        return rec.model_copy(deep=True) if rec is not None else None

    async def save(self, record: JobRecord) -> None:
        record.touch()
        self._records[record.job_id] = record.model_copy(deep=True)

    async def list(self, limit: int = 50) -> list[JobRecord]:
        records = sorted(
            self._records.values(), key=lambda r: r.created_at, reverse=True
        )
        return [r.model_copy(deep=True) for r in records[:limit]]
