"""Tests for the per-job Docker sandbox launcher (mocked docker client)."""

from __future__ import annotations

import base64

import pytest

from agent_runtime import sandbox_runner
from agent_runtime.config import WORKFLOW_IMAGE
from agent_runtime.constants import (
    ENV_GOOGLE_APP_CREDS,
    ENV_JOB_INPUT,
    SANDBOX_GCP_CREDS_PATH,
    SANDBOX_RESULT_PREFIX,
)
from agent_runtime.models import JobSpec


def _result_stdout(answer: str) -> bytes:
    enc = base64.b64encode(answer.encode())
    return (SANDBOX_RESULT_PREFIX + enc.decode()).encode()


class FakeContainer:
    def __init__(self, status: int, stdout: bytes = b"", stderr: bytes = b"") -> None:
        self._status = status
        self._stdout = stdout
        self._stderr = stderr
        self.removed = False

    def wait(self, timeout=None):
        return {"StatusCode": self._status}

    def logs(self, stdout=True, stderr=False):
        return self._stdout if stdout else self._stderr

    def remove(self, force=False):
        self.removed = True


class FakeContainers:
    def __init__(self, container: FakeContainer) -> None:
        self._c = container
        self.run_kwargs: dict | None = None

    def run(self, **kwargs):
        self.run_kwargs = kwargs
        return self._c


class FakeClient:
    def __init__(self, container: FakeContainer) -> None:
        self.containers = FakeContainers(container)


def test_run_in_sandbox_success_and_run_args():
    container = FakeContainer(0, stdout=_result_stdout("# out"))
    client = FakeClient(container)

    res = sandbox_runner.run_in_sandbox(
        JobSpec(session_id="s1", message="hi"),
        ["mom"],
        {"AGENT_API_KEY": "secret"},
        "job-1",
        "run-1",
        client=client,
    )

    assert isinstance(res, str)
    assert res == "# out"

    kw = client.containers.run_kwargs
    assert kw["image"] == WORKFLOW_IMAGE
    assert kw["environment"]["AGENT_API_KEY"] == "secret"
    assert ENV_JOB_INPUT in kw["environment"]  # job passed in via env (option a)
    assert kw["labels"] == {"k2.job_id": "job-1", "k2.run_id": "run-1"}
    assert kw["cap_drop"] == ["ALL"]
    assert kw["read_only"] is False  # relaxed for the Antigravity SDK
    assert container.removed is True  # --rm cleanup


def test_run_in_sandbox_mounts_gcp_credentials(tmp_path):
    key = tmp_path / "sa-key.json"
    key.write_text("{}")
    container = FakeContainer(0, stdout=_result_stdout("# out"))
    client = FakeClient(container)

    sandbox_runner.run_in_sandbox(
        JobSpec(session_id="s1", message="hi"),
        [],
        {ENV_GOOGLE_APP_CREDS: str(key)},
        "job-1",
        "run-1",
        client=client,
    )

    kw = client.containers.run_kwargs
    # Key is bind-mounted read-only at the fixed in-container path...
    assert kw["volumes"][str(key)] == {"bind": SANDBOX_GCP_CREDS_PATH, "mode": "ro"}
    # ...and ADC is redirected to that path inside the container.
    assert kw["environment"][ENV_GOOGLE_APP_CREDS] == SANDBOX_GCP_CREDS_PATH


def test_run_in_sandbox_missing_creds_file_skips_mount(tmp_path):
    container = FakeContainer(0, stdout=_result_stdout("# out"))
    client = FakeClient(container)

    sandbox_runner.run_in_sandbox(
        JobSpec(session_id="s1", message="hi"),
        [],
        {ENV_GOOGLE_APP_CREDS: str(tmp_path / "does-not-exist.json")},
        "job-1",
        "run-1",
        client=client,
    )

    kw = client.containers.run_kwargs
    assert "volumes" not in kw  # nothing mounted when the file is absent


def test_run_in_sandbox_nonzero_exit_raises():
    container = FakeContainer(1, stdout=b"", stderr=b"boom")
    client = FakeClient(container)
    with pytest.raises(RuntimeError, match="boom"):
        sandbox_runner.run_in_sandbox(
            JobSpec(session_id="s1", message="hi"), [], {}, "j", "r", client=client
        )
    assert container.removed is True


def test_run_in_sandbox_no_marker_raises():
    container = FakeContainer(0, stdout=b"no marker here")
    client = FakeClient(container)
    with pytest.raises(RuntimeError, match="no result marker"):
        sandbox_runner.run_in_sandbox(
            JobSpec(session_id="s1", message="hi"), [], {}, "j", "r", client=client
        )
