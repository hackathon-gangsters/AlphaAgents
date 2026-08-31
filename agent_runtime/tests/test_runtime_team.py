"""Tests for the neutral analyst team (mocked agent calls — no network/Gemini)."""

from __future__ import annotations

from agent_runtime.models import Message
from agent_runtime.workflow import team
from agent_runtime.workflow.prompts import ANALYST_ORCHESTRATOR_INSTRUCTIONS


async def test_run_analysis_team_returns_bundle(monkeypatch):
    import agent_runtime.workflow.analyst.team as analyst_team
    from agent_runtime.workflow.analyst.schema import AnalystTeamBundle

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

    result = await team.run_analysis_team(
        "analyze NVDA",
        [Message(role="user", content="hi there")],
        ["momentum"],
    )

    assert isinstance(result, AnalystTeamBundle)
    assert result.research_question == "analyze NVDA"
    assert len(result.analyst_reports) == 5
    assert len(result.evidence) == 5  # one finding per analyst
    assert all(e.evidence_id.endswith("_01") for e in result.evidence)
    # Evidence carries the finding's real data, not a re-wrapped claim string.
    assert all(e.data == {"value": 1} for e in result.evidence)


async def test_run_analysis_team_only_runs_selected_analysts(monkeypatch):
    import agent_runtime.workflow.analyst.team as analyst_team

    async def fake_select_macro_only(prompt):
        return [s for s in analyst_team.ANALYST_SUBAGENTS if s.name == "macro_analyst"]

    async def fake_run_one_analyst(spec, prompt):
        key = analyst_team.ANALYST_KEYS[spec.name]
        return {"analyst": key, "findings": [], "limitations": []}

    monkeypatch.setattr(analyst_team, "select_relevant_analysts", fake_select_macro_only)
    monkeypatch.setattr(analyst_team, "run_one_analyst", fake_run_one_analyst)

    result = await team.run_analysis_team(
        "what will the Fed do to rates next quarter?",
        [],
        [],
    )

    assert len(result.analyst_reports) == 1
    assert result.analyst_reports[0].analyst == "macro"


async def test_select_relevant_analysts_falls_back_to_all_on_failure(monkeypatch):
    import agent_runtime.workflow.analyst.team as analyst_team

    async def fake_run_agent_with_response_model(config, prompt, response_model, **kwargs):
        raise RuntimeError("agent unavailable")

    monkeypatch.setattr(
        analyst_team, "run_agent_with_response_model", fake_run_agent_with_response_model
    )

    selected = await analyst_team.select_relevant_analysts("analyze NVDA")

    assert selected == analyst_team.ANALYST_SUBAGENTS


async def test_select_relevant_analysts_falls_back_on_unrecognized_names(monkeypatch):
    import agent_runtime.workflow.analyst.team as analyst_team
    from agent_runtime.workflow.analyst.schema import AnalystSelection

    async def fake_run_agent_with_response_model(config, prompt, response_model, **kwargs):
        return AnalystSelection(selected_analysts=["not_a_real_analyst"], rationale="oops")

    monkeypatch.setattr(
        analyst_team, "run_agent_with_response_model", fake_run_agent_with_response_model
    )

    selected = await analyst_team.select_relevant_analysts("analyze NVDA")

    assert selected == analyst_team.ANALYST_SUBAGENTS


def test_orchestrator_prompt_routes_to_relevant_analysts():
    prompt = ANALYST_ORCHESTRATOR_INSTRUCTIONS
    assert "Select only the analysts relevant" in prompt
    assert "market_analyst" in prompt
    assert "macro_analyst" in prompt
