"""Per-job Docker sandbox launcher"""

from __future__ import annotations

import base64
import json
import logging
from typing import Any

import docker

from agent_runtime.config import (
    AGENT_BACKEND,
    SANDBOX_TIMEOUT_SECONDS,
    TRACE_COLLECTOR_URL,
    WORKFLOW_IMAGE,
    WORKFLOW_NETWORK,
)
from agent_runtime.constants import (
    ENV_AGENT_BACKEND,
    ENV_JOB_ID,
    ENV_JOB_INPUT,
    ENV_TRACE_COLLECTOR_URL,
    SANDBOX_RESULT_PREFIX,
)
from agent_runtime.models import JobSpec

logger = logging.getLogger(__name__)


def run_in_sandbox(
    spec: JobSpec,
    skills: list[str],
    secrets: dict[str, str],
    job_id: str,
    run_id: str,
    client: Any | None = None,
) -> str:
    """Run one job in a fresh container and return its answer string."""
    client = client or docker.from_env()  # reads DOCKER_HOST from the env

    payload = json.dumps({"spec": spec.model_dump(), "skills": skills})
    run_kwargs: dict[str, Any] = {
        "image": WORKFLOW_IMAGE,
        "command": ["python", "-m", "agent_runtime.workflow_runner"],
        "environment": {
            **secrets,
            ENV_JOB_INPUT: payload,
            # Let the child stream agent/subagent activity back to the collector.
            ENV_JOB_ID: job_id,
            ENV_TRACE_COLLECTOR_URL: TRACE_COLLECTOR_URL,
            # Select which agent SDK the child runs (antigravity | openai).
            ENV_AGENT_BACKEND: AGENT_BACKEND.value,
        },
        "labels": {"k2.job_id": job_id, "k2.run_id": run_id},
        "mem_limit": "1g",
        "nano_cpus": 1_000_000_000,  # 1 CPU
        "cap_drop": ["ALL"],
        "read_only": False,  # Antigravity SDK needs a writable workspace / binary discovery
        "tmpfs": {"/tmp": ""},
        "detach": True,
    }
    if WORKFLOW_NETWORK:
        run_kwargs["network"] = WORKFLOW_NETWORK

    container = client.containers.run(**run_kwargs)
    try:
        outcome = container.wait(timeout=SANDBOX_TIMEOUT_SECONDS)
        status_code = (
            outcome.get("StatusCode", 1) if isinstance(outcome, dict) else int(outcome)
        )
        stdout = container.logs(stdout=True, stderr=False).decode("utf-8", "replace")
        if status_code != 0:
            stderr = container.logs(stdout=False, stderr=True).decode(
                "utf-8", "replace"
            )
            raise RuntimeError(f"sandbox exited {status_code}: {stderr.strip()[-500:]}")
        return _parse_result(stdout)
    finally:
        try:
            container.remove(force=True)
        except Exception:  # noqa: BLE001 - best-effort cleanup
            logger.warning("Failed to remove sandbox container for job %s", job_id)


def _parse_result(stdout: str) -> str:
    """Extract the base64-encoded answer the child printed to stdout."""
    for line in reversed(stdout.splitlines()):
        if line.startswith(SANDBOX_RESULT_PREFIX):
            encoded = line[len(SANDBOX_RESULT_PREFIX) :]
            return base64.b64decode(encoded).decode("utf-8")
    raise RuntimeError("sandbox produced no result marker")
