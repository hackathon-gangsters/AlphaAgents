"""Tests for the in-container workflow runner (mocked Agent -> stdout result).

Sync tests: ``workflow_runner.main`` calls ``run_workflow`` which uses
``asyncio.run`` internally, so these must not run inside an event loop.
"""

from __future__ import annotations

import base64
import json

from google.antigravity import types as ag_types

from agent_runtime import workflow_runner
from agent_runtime.constants import ENV_JOB_INPUT, SANDBOX_RESULT_PREFIX
from agent_runtime.models import JobResultEnvelope
from agent_runtime.tests.fixtures.research import (
    insufficient_campaign,
    research_request,
)
from agent_runtime.workflow.backends import antigravity_backend


class _FakeResponse:
    @property
    def chunks(self):
        async def _gen():
            yield ag_types.Text(step_index=0, text="TEAM ANSWER")

        return _gen()


class _FakeAgent:
    def __init__(self, config) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def chat(self, prompt: str):
        return _FakeResponse()


def test_runner_emits_team_answer(monkeypatch, capsys):
    # Default AGENT_BACKEND is antigravity; patch the SDK Agent it drives.
    monkeypatch.setattr(antigravity_backend, "Agent", _FakeAgent)
    payload = {
        "spec": {"session_id": "s1", "message": "analyze NVDA", "history": []},
        "skills": [],
    }
    monkeypatch.setenv(ENV_JOB_INPUT, json.dumps(payload))

    assert workflow_runner.main() == 0

    out = capsys.readouterr().out
    line = next(ln for ln in out.splitlines() if ln.startswith(SANDBOX_RESULT_PREFIX))
    result = JobResultEnvelope.model_validate_json(
        base64.b64decode(line[len(SANDBOX_RESULT_PREFIX) :]).decode()
    )
    assert result.schema_version == "1"
    assert result.kind == "analyst_text"
    assert result.payload.text == "TEAM ANSWER"


def test_runner_roundtrips_typed_research_result(monkeypatch, capsys):
    expected = JobResultEnvelope(
        kind="research_campaign",
        payload=insufficient_campaign(),
    )
    seen: dict[str, object] = {}

    def fake_workflow(spec, skills, secrets):
        seen.update(spec=spec, skills=skills, secrets=secrets)
        return expected

    payload = {
        "spec": {
            "session_id": "research-runner",
            "message": "typed research",
            "workflow_kind": "research",
            "research_request": research_request().model_dump(mode="json"),
        },
        "skills": [],
    }
    monkeypatch.setattr(workflow_runner, "run_workflow", fake_workflow)
    monkeypatch.setenv(ENV_JOB_INPUT, json.dumps(payload))

    assert workflow_runner.main() == 0

    out = capsys.readouterr().out
    line = next(ln for ln in out.splitlines() if ln.startswith(SANDBOX_RESULT_PREFIX))
    result = JobResultEnvelope.model_validate_json(
        base64.b64decode(line[len(SANDBOX_RESULT_PREFIX) :]).decode()
    )
    assert seen["spec"].research_request == research_request()
    assert result == expected
