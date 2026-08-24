"""Job store interface.

Owns durable job state (status, result, error).  The API writes new records
here and reads them for status polling; the Inngest step updates them as jobs
run.  Methods are async so callers ``await`` the store directly (Redis uses the
``redis.asyncio`` client).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from agent_runtime.models import JobRecord


class JobStore(ABC):
    @abstractmethod
    async def create(self, record: JobRecord) -> None:
        """Persist a brand-new job record."""

    @abstractmethod
    async def get(self, job_id: str) -> JobRecord | None:
        """Fetch a record by id, or ``None`` if unknown/expired."""

    @abstractmethod
    async def save(self, record: JobRecord) -> None:
        """Persist an updated record (refreshes ``updated_at``)."""

    @abstractmethod
    async def list(self, limit: int = 50) -> list[JobRecord]:
        """Return the most recent records, newest first."""
