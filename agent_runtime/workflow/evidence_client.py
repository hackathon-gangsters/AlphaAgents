"""Neutral evidence client — runs inside the alphaagent-workflow sandbox.

The analyst pipeline pushes each ``EvidenceRecord`` to the runtime-api collector
(``POST {TRACE_COLLECTOR_URL}/internal/evidence/{K2_JOB_ID}``) because the
sandbox has no Redis access.  It is best-effort: a failed post never breaks the
agent run, and when the collector / job id are unset (e.g. a standalone run or
unit tests) ``emit`` is a no-op.  Reuses the trace collector base URL and job id.
"""

from __future__ import annotations

import logging
import os

import httpx

from agent_runtime.constants import ENV_JOB_ID, ENV_TRACE_COLLECTOR_URL
from agent_runtime.workflow.analyst.schema import EvidenceRecord

logger = logging.getLogger(__name__)

_JOB_ID = os.environ.get(ENV_JOB_ID, "")
_COLLECTOR = os.environ.get(ENV_TRACE_COLLECTOR_URL, "").rstrip("/")

_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=5.0)
    return _client


async def emit(record: EvidenceRecord) -> None:
    """Best-effort POST of one evidence record to the collector (no-op if unset)."""
    if not _COLLECTOR or not _JOB_ID:
        return
    try:
        resp = await _get_client().post(
            f"{_COLLECTOR}/internal/evidence/{_JOB_ID}",
            content=record.model_dump_json(),
            headers={"content-type": "application/json"},
        )
        if resp.status_code >= 400:
            logger.warning(
                "evidence emit for %s got HTTP %s from collector",
                record.evidence_id,
                resp.status_code,
            )
    except Exception as exc:  # noqa: BLE001 - evidence must never break the agent run
        logger.warning("evidence emit failed for %s: %s", record.evidence_id, exc)
