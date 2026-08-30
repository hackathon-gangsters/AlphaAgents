"""Tests for the per-job Docker sandbox launcher (mocked docker client)."""

from __future__ import annotations

import base64

import pytest
from requests.exceptions import ChunkedEncodingError, ReadTimeout

from agent_runtime import sandbox_runner
from agent_runtime.config import WORKFLOW_IMAGE
from agent_runtime.constants import (
    ENV_AGENT_BACKEND,
    ENV_GOOGLE_APP_CREDS,
    ENV_JOB_INPUT,
    ENV_REDIS_URL,
    ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS,
    ENV_YFINANCE_TIMEOUT,
    SANDBOX_GCP_CREDS_PATH,
    SANDBOX_RESULT_PREFIX,
)
from agent_runtime.models import AnalystTextResult, JobResultEnvelope, JobSpec
from agent_runtime.tests.fixtures.research import (
    insufficient_campaign,
    research_request,
)
from agent_runtime.tests.test_validation_report import _review
from agent_runtime.workflow.validation.report import compile_validation_report
from agent_runtime.workflow.validation.results import ValidationRunResult


def _result_stdout(result: JobResultEnvelope) -> bytes:
    enc = base64.b64encode(result.model_dump_json().encode())
    return (SANDBOX_RESULT_PREFIX + enc.decode()).encode()


def _analyst_result(text: str = "# out") -> JobResultEnvelope:
    return JobResultEnvelope(kind="analyst_text", payload=AnalystTextResult(text=text))


class FakeContainer:
    def __init__(
        self,
        status: int,
        stdout: bytes = b"",
        stderr: bytes = b"",
        reload_error: Exception | None = None,
        state: str = "exited",
    ) -> None:
        self._status = status
        self._stdout = stdout
        self._stderr = stderr
        self._reload_error = reload_error
        self.removed = False
        self.reload_count = 0
        self.attrs = {"State": {"Status": state, "ExitCode": status}}

    def reload(self):
        self.reload_count += 1
        if self._reload_error is not None:
            raise self._reload_error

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
    container = FakeContainer(0, stdout=_result_stdout(_analyst_result()))
    client = FakeClient(container)

    res = sandbox_runner.run_in_sandbox(
        JobSpec(session_id="s1", message="hi"),
        ["mom"],
        {"AGENT_API_KEY": "secret"},
        "job-1",
        "run-1",
        client=client,
    )

    assert isinstance(res, JobResultEnvelope)
    assert res == _analyst_result()

    kw = client.containers.run_kwargs
    assert kw["image"] == WORKFLOW_IMAGE
    assert kw["environment"]["AGENT_API_KEY"] == "secret"
    assert ENV_JOB_INPUT in kw["environment"]  # job passed in via env (option a)
    assert kw["environment"][ENV_AGENT_BACKEND] in {"antigravity", "openai"}
    assert float(kw["environment"][ENV_YFINANCE_TIMEOUT]) > 0
    assert int(kw["environment"][ENV_VALIDATION_ACQUISITION_MAX_ATTEMPTS]) >= 1
    assert ENV_REDIS_URL not in kw["environment"]
    assert kw["labels"] == {"k2.job_id": "job-1", "k2.run_id": "run-1"}
    assert kw["cap_drop"] == ["ALL"]
    assert kw["read_only"] is False  # relaxed for the Antigravity SDK
    assert container.removed is True  # --rm cleanup
    assert container.reload_count == 1


def test_run_in_sandbox_mounts_gcp_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox_runner, "USE_VERTEX", True)
    key = tmp_path / "sa-key.json"
    key.write_text("{}")
    container = FakeContainer(0, stdout=_result_stdout(_analyst_result()))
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


def test_run_in_sandbox_falls_back_to_user_adc(tmp_path, monkeypatch):
    """With no explicit key, the host's gcloud ADC file is mounted."""
    monkeypatch.setattr(sandbox_runner, "USE_VERTEX", True)
    monkeypatch.setattr(sandbox_runner, "GCP_CREDENTIALS_FILE", None)
    adc = tmp_path / "application_default_credentials.json"
    adc.write_text("{}")
    monkeypatch.setattr(sandbox_runner, "_default_adc_path", lambda: str(adc))
    container = FakeContainer(0, stdout=_result_stdout(_analyst_result()))
    client = FakeClient(container)

    sandbox_runner.run_in_sandbox(
        JobSpec(session_id="s1", message="hi"), [], {}, "job-1", "run-1", client=client
    )

    kw = client.containers.run_kwargs
    assert kw["volumes"][str(adc)] == {"bind": SANDBOX_GCP_CREDS_PATH, "mode": "ro"}
    assert kw["environment"][ENV_GOOGLE_APP_CREDS] == SANDBOX_GCP_CREDS_PATH


def test_run_in_sandbox_no_mount_when_vertex_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox_runner, "USE_VERTEX", False)
    key = tmp_path / "sa-key.json"
    key.write_text("{}")
    container = FakeContainer(0, stdout=_result_stdout(_analyst_result()))
    client = FakeClient(container)

    sandbox_runner.run_in_sandbox(
        JobSpec(session_id="s1", message="hi"),
        [],
        {ENV_GOOGLE_APP_CREDS: str(key)},
        "job-1",
        "run-1",
        client=client,
    )

    assert "volumes" not in client.containers.run_kwargs


def test_run_in_sandbox_missing_creds_file_skips_mount(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox_runner, "USE_VERTEX", True)
    monkeypatch.setattr(sandbox_runner, "GCP_CREDENTIALS_FILE", None)
    monkeypatch.setattr(
        sandbox_runner, "_default_adc_path", lambda: str(tmp_path / "no-adc.json")
    )
    container = FakeContainer(0, stdout=_result_stdout(_analyst_result()))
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
    assert "volumes" not in kw  # nothing mounted when no credential file exists


def test_run_in_sandbox_nonzero_exit_raises():
    container = FakeContainer(1, stdout=b"", stderr=b"boom")
    client = FakeClient(container)
    with pytest.raises(RuntimeError, match="boom"):
        sandbox_runner.run_in_sandbox(
            JobSpec(session_id="s1", message="hi"), [], {}, "j", "r", client=client
        )
    assert container.removed is True


@pytest.mark.parametrize(
    "wait_error", [ReadTimeout("wait"), ChunkedEncodingError("wait")]
)
def test_run_in_sandbox_classifies_deadline_transport_failures_as_timeouts(
    monkeypatch, wait_error
):
    container = FakeContainer(0, reload_error=wait_error)
    client = FakeClient(container)
    monkeypatch.setattr(sandbox_runner, "SANDBOX_TIMEOUT_SECONDS", 1_800)
    monotonic_values = iter((100.0, 1_899.5))
    monkeypatch.setattr(
        sandbox_runner.time, "monotonic", lambda: next(monotonic_values)
    )

    with pytest.raises(
        sandbox_runner.SandboxTimeoutError,
        match="sandbox exceeded the 1800-second wall-clock limit",
    ):
        sandbox_runner.run_in_sandbox(
            JobSpec(session_id="s1", message="hi"), [], {}, "j", "r", client=client
        )

    assert container.reload_count == 1
    assert container.removed is True


def test_run_in_sandbox_preserves_early_chunked_response_as_transport_failure(monkeypatch):
    container = FakeContainer(
        0, reload_error=ChunkedEncodingError("connection closed")
    )
    client = FakeClient(container)
    monkeypatch.setattr(sandbox_runner, "SANDBOX_TIMEOUT_SECONDS", 1_800)
    monotonic_values = iter((100.0, 101.0))
    monkeypatch.setattr(
        sandbox_runner.time, "monotonic", lambda: next(monotonic_values)
    )

    with pytest.raises(
        RuntimeError,
        match="sandbox wait transport failed before the wall-clock limit.*ChunkedEncodingError",
    ):
        sandbox_runner.run_in_sandbox(
            JobSpec(session_id="s1", message="hi"), [], {}, "j", "r", client=client
        )

    assert container.removed is True


def test_run_in_sandbox_enforces_configured_deadline_without_docker_wait(monkeypatch):
    container = FakeContainer(0, state="running")
    client = FakeClient(container)
    monkeypatch.setattr(sandbox_runner, "SANDBOX_TIMEOUT_SECONDS", 1_800)
    monotonic_values = iter((100.0, 1_900.0))
    monkeypatch.setattr(
        sandbox_runner.time, "monotonic", lambda: next(monotonic_values)
    )

    with pytest.raises(
        sandbox_runner.SandboxTimeoutError,
        match="sandbox exceeded the 1800-second wall-clock limit",
    ):
        sandbox_runner.run_in_sandbox(
            JobSpec(session_id="s1", message="hi"), [], {}, "j", "r", client=client
        )

    assert container.reload_count == 1
    assert container.removed is True


def test_run_in_sandbox_no_marker_raises():
    container = FakeContainer(0, stdout=b"no marker here")
    client = FakeClient(container)
    with pytest.raises(RuntimeError, match="no result marker"):
        sandbox_runner.run_in_sandbox(
            JobSpec(session_id="s1", message="hi"), [], {}, "j", "r", client=client
        )


def test_run_in_sandbox_rejects_invalid_result_envelope():
    encoded = base64.b64encode(b'{"schema_version":"1","kind":"unknown"}')
    container = FakeContainer(
        0, stdout=(SANDBOX_RESULT_PREFIX + encoded.decode()).encode()
    )
    client = FakeClient(container)

    with pytest.raises(RuntimeError, match="invalid result envelope"):
        sandbox_runner.run_in_sandbox(
            JobSpec(session_id="s1", message="hi"), [], {}, "j", "r", client=client
        )


def test_parse_result_roundtrips_full_validation_evidence():
    review = _review()
    result = JobResultEnvelope(
        kind="validation_run",
        payload=ValidationRunResult(
            experiment=review.experiment,
            investigator_reports=review.investigator_reports,
            verdict=review.verdict,
            report=compile_validation_report(review),
        ),
    )
    stdout = _result_stdout(result).decode()

    restored = sandbox_runner._parse_result(stdout)

    assert restored == result
    assert restored.payload.experiment.evidence is not None


def test_parse_result_roundtrips_research_campaign():
    result = JobResultEnvelope(
        kind="research_campaign",
        payload=insufficient_campaign(),
    )

    restored = sandbox_runner._parse_result(_result_stdout(result).decode())

    assert restored == result
    assert restored.payload == insufficient_campaign()


def test_sandbox_encodes_the_typed_research_request():
    container = FakeContainer(0, stdout=_result_stdout(_analyst_result()))
    client = FakeClient(container)
    spec = JobSpec(
        session_id="research-sandbox",
        message="research",
        workflow_kind="research",
        research_request=research_request(),
    )

    sandbox_runner.run_in_sandbox(spec, [], {}, "job", "run", client=client)

    payload = client.containers.run_kwargs["environment"][ENV_JOB_INPUT]
    assert '"workflow_kind": "research"' in payload
    assert '"research_request"' in payload
