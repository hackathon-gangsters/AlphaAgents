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
    answer = base64.b64decode(line[len(SANDBOX_RESULT_PREFIX) :]).decode()
    assert answer == "TEAM ANSWER"
