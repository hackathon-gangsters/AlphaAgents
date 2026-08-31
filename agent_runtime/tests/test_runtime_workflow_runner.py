"""Tests for the in-container workflow runner (mocked agent calls -> stdout result).

Sync tests: ``workflow_runner.main`` calls ``run_workflow`` which uses
``asyncio.run`` internally, so these must not run inside an event loop.
"""

from __future__ import annotations

import base64
import json

from agent_runtime import workflow_runner
from agent_runtime.constants import ENV_JOB_INPUT, SANDBOX_RESULT_PREFIX
from agent_runtime.models import JobResultEnvelope
from agent_runtime.tests.fixtures.research import (
    insufficient_campaign,
    research_request,
)


def test_runner_emits_analyst_bundle(monkeypatch, capsys):
    # Mocked at the analyst-subagent level so this test is agnostic to
    # AGENT_BACKEND (antigravity vs. openai) and never touches the network.
    import agent_runtime.workflow.analyst.team as analyst_team

    async def fake_select_all(prompt):
        return list(analyst_team.ANALYST_SUBAGENTS)

    async def fake_run_one_analyst(spec, prompt):
        key = analyst_team.ANALYST_KEYS[spec.name]
        return {
            "analyst": key,
            "findings": [
                {"evidence_id": f"{key}_01", "claim": f"{key} claim", "data": {"value": 1}},
            ],
            "limitations": [],
        }

    monkeypatch.setattr(analyst_team, "select_relevant_analysts", fake_select_all)
    monkeypatch.setattr(analyst_team, "run_one_analyst", fake_run_one_analyst)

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
    assert result.kind == "analyst_bundle"
    assert result.payload.research_question == "analyze NVDA"
    assert len(result.payload.analyst_reports) == 5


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
