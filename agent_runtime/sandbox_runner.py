"""Per-job Docker sandbox launcher"""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from typing import Any

import docker
from requests.exceptions import ChunkedEncodingError, ReadTimeout

from agent_runtime.config import (
    AGENT_BACKEND,
    GCP_CREDENTIALS_FILE,
    SANDBOX_TIMEOUT_SECONDS,
    TRACE_COLLECTOR_URL,
    USE_VERTEX,
    VALIDATION_ACQUISITION_MAX_ATTEMPTS,
    WORKFLOW_IMAGE,
    WORKFLOW_NETWORK,
    YFINANCE_TIMEOUT_SECONDS,
)
from agent_runtime.constants import (
    ENV_AGENT_BACKEND,
    ENV_GOOGLE_APP_CREDS,
    ENV_JOB_ID,
    ENV_JOB_INPUT,
    ENV_TRACE_COLLECTOR_URL,
    ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS,
    ENV_YFINANCE_TIMEOUT,
    SANDBOX_GCP_CREDS_PATH,
    SANDBOX_RESULT_PREFIX,
)
from agent_runtime.models import JobResultEnvelope, JobSpec

logger = logging.getLogger(__name__)

_TIMEOUT_CLASSIFICATION_GRACE_SECONDS = 1.0
_SANDBOX_STATUS_POLL_INTERVAL_SECONDS = 1.0


class SandboxTimeoutError(TimeoutError):
    """The sandbox exceeded its configured wall-clock deadline."""


def run_in_sandbox(
    spec: JobSpec,
    skills: list[str],
    secrets: dict[str, str],
    job_id: str,
    run_id: str,
    client: Any | None = None,
) -> JobResultEnvelope:
    """Run one job in a fresh container and return its validated result."""
    client = client or docker.from_env()  # reads DOCKER_HOST from the env

    # ``JobSpec`` now carries dated typed requests.  Use Pydantic's JSON mode
    # so dates and every nested immutable artifact cross the env boundary in
    # the same representation the child validates.
    payload = json.dumps({"spec": spec.model_dump(mode="json"), "skills": skills})
    environment: dict[str, str] = {
        **secrets,
        ENV_JOB_INPUT: payload,
        # Let the child stream agent/subagent activity back to the collector.
        ENV_JOB_ID: job_id,
        ENV_TRACE_COLLECTOR_URL: TRACE_COLLECTOR_URL,
        # The workflow process must receive external-provider controls; it
        # deliberately receives neither REDIS_URL nor Docker credentials.
        ENV_YFINANCE_TIMEOUT: str(YFINANCE_TIMEOUT_SECONDS),
        ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS: str(
            VALIDATION_ACQUISITION_MAX_ATTEMPTS
        ),
        # Select which agent SDK the child runs (antigravity | openai).
        ENV_AGENT_BACKEND: AGENT_BACKEND.value,
    }
    run_kwargs: dict[str, Any] = {
        "image": WORKFLOW_IMAGE,
        "command": ["python", "-m", "agent_runtime.workflow_runner"],
        "environment": environment,
        "labels": {"k2.job_id": job_id, "k2.run_id": run_id},
        "mem_limit": "1g",
        "nano_cpus": 1_000_000_000,  # 1 CPU
        "cap_drop": ["ALL"],
        "read_only": False,  # Antigravity SDK needs a writable workspace / binary discovery
        "tmpfs": {"/tmp": ""},
        "detach": True,
    }

    # Vertex AI (Standard mode) authenticates via a service-account key. Bind-mount
    # it read-only into the container and point ADC at the in-container path (the
    # host path from GOOGLE_APPLICATION_CREDENTIALS is meaningless inside).
    creds_mount = _gcp_credentials_mount(secrets, environment)
    if creds_mount:
        run_kwargs["volumes"] = {**run_kwargs.get("volumes", {}), **creds_mount}

    if WORKFLOW_NETWORK:
        run_kwargs["network"] = WORKFLOW_NETWORK

    container = client.containers.run(**run_kwargs)
    try:
        outcome = _wait_for_sandbox(container)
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


def _wait_for_sandbox(container: Any) -> Any:
    """Poll container state without holding a Docker proxy connection open."""
    started_at = time.monotonic()
    deadline = started_at + SANDBOX_TIMEOUT_SECONDS
    while True:
        try:
            container.reload()
        except (ReadTimeout, ChunkedEncodingError) as exc:
            _raise_wait_transport_error(exc, started_at)

        state = container.attrs.get("State", {})
        if state.get("Status") in {"exited", "dead"}:
            status_code = state.get("ExitCode")
            return {"StatusCode": status_code if isinstance(status_code, int) else 1}

        remaining_seconds = deadline - time.monotonic()
        if remaining_seconds <= 0:
            raise SandboxTimeoutError(
                "sandbox exceeded the "
                f"{SANDBOX_TIMEOUT_SECONDS}-second wall-clock limit"
            )
        time.sleep(min(_SANDBOX_STATUS_POLL_INTERVAL_SECONDS, remaining_seconds))


def _raise_wait_transport_error(exc: Exception, started_at: float) -> None:
    """Classify a Docker status-request failure using the elapsed job time."""
    elapsed_seconds = time.monotonic() - started_at
    timeout_threshold = max(
        0.0, SANDBOX_TIMEOUT_SECONDS - _TIMEOUT_CLASSIFICATION_GRACE_SECONDS
    )
    if elapsed_seconds >= timeout_threshold:
        raise SandboxTimeoutError(
            "sandbox exceeded the "
            f"{SANDBOX_TIMEOUT_SECONDS}-second wall-clock limit"
        ) from exc
    raise RuntimeError(
        "sandbox wait transport failed before the wall-clock limit "
        f"after {elapsed_seconds:.1f} seconds: {type(exc).__name__}: {exc}"
    ) from exc


def _default_adc_path() -> str:
    """Well-known gcloud Application Default Credentials path on the host.

    Written by ``gcloud auth application-default login``. Honors CLOUDSDK_CONFIG
    when set, otherwise falls back to ``~/.config/gcloud``.
    """
    base = os.environ.get("CLOUDSDK_CONFIG") or os.path.join(
        os.path.expanduser("~"), ".config", "gcloud"
    )
    return os.path.join(base, "application_default_credentials.json")


def _gcp_credentials_mount(
    secrets: dict[str, str], environment: dict[str, str]
) -> dict[str, dict[str, str]] | None:
    """Bind-mount GCP credentials into the sandbox for Vertex AI auth.

    Resolution order (first existing file wins):
      1. ``GOOGLE_APPLICATION_CREDENTIALS`` (forwarded secret or service config)
         — a service-account key, preferred for CI/production.
      2. The host's user ADC file from ``gcloud auth application-default login``
         — convenient for local dev without a service account.

    The chosen file is mounted read-only at a fixed in-container path and
    ``GOOGLE_APPLICATION_CREDENTIALS`` is rewritten so ADC resolves inside the
    container. Returns ``None`` when Vertex is disabled or no credential exists.
    """
    if not USE_VERTEX:
        return None

    explicit = secrets.get(ENV_GOOGLE_APP_CREDS) or GCP_CREDENTIALS_FILE
    host_path = explicit or _default_adc_path()
    if not os.path.isfile(host_path):
        logger.warning(
            "No GCP credentials found for the Vertex sandbox (checked %s). "
            "Set GOOGLE_APPLICATION_CREDENTIALS to a service-account key or run "
            "`gcloud auth application-default login`; Vertex jobs will fail to auth.",
            host_path,
        )
        return None

    # Override the env var so the child reads the credential at the mounted path.
    environment[ENV_GOOGLE_APP_CREDS] = SANDBOX_GCP_CREDS_PATH
    logger.info("Mounting GCP credentials into sandbox from %s", host_path)
    return {
        os.path.abspath(host_path): {
            "bind": SANDBOX_GCP_CREDS_PATH,
            "mode": "ro",
        }
    }


def _parse_result(stdout: str) -> JobResultEnvelope:
    """Extract and validate the base64-encoded result from child stdout."""
    for line in reversed(stdout.splitlines()):
        if line.startswith(SANDBOX_RESULT_PREFIX):
            encoded = line[len(SANDBOX_RESULT_PREFIX) :]
            try:
                decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
                return JobResultEnvelope.model_validate_json(decoded)
            except Exception as exc:  # noqa: BLE001 - normalize child transport errors.
                raise RuntimeError(
                    "sandbox produced an invalid result envelope: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc
    raise RuntimeError("sandbox produced no result marker")
