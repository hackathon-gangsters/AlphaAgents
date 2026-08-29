"""Tests for the neutral analyst team + backend dispatch in team.py."""

from __future__ import annotations

from agent_runtime.models import Message
from agent_runtime.workflow import team
from agent_runtime.workflow.backends import Capability
from agent_runtime.workflow.prompts import FUNDAMENTAL_INSTRUCTIONS, NEWS_INSTRUCTIONS


def test_analyst_team_neutral_shape():
    subs = {s.name: s for s in team.ANALYST_TEAM.subagents}
    assert set(subs) == {
        "news_sentiment_analyst",
        "fundamental_analyst",
        "market_analyst",
    }
    # News/fundamental keep their instructions and default web capabilities.
    assert subs["news_sentiment_analyst"].instructions == NEWS_INSTRUCTIONS
    assert subs["fundamental_analyst"].instructions == FUNDAMENTAL_INSTRUCTIONS
    for name in ("news_sentiment_analyst", "fundamental_analyst"):
        assert subs[name].capabilities == frozenset(
            {Capability.SEARCH_WEB, Capability.READ_URL}
        )
        assert subs[name].custom_tools == ()
    # Market analyst is deterministic tools only, no web.
    market = subs["market_analyst"]
    assert market.capabilities == frozenset()
    assert {t.__name__ for t in market.custom_tools} == {
        "get_market_snapshot",
        "calculate_market_metrics",
    }


async def test_run_team_dispatches_to_selected_backend(monkeypatch):
    captured: dict = {}

    class _FakeBackend:
        async def run(self, team_spec, prompt: str) -> str:
            captured["team"] = team_spec
            captured["prompt"] = prompt
            return "FINAL ANSWER"

    monkeypatch.setattr(team, "get_backend", lambda: _FakeBackend())

    out = await team.run_team(
        "analyze NVDA",
        [Message(role="user", content="hi there")],
        ["momentum"],
    )

    assert out == "FINAL ANSWER"
    assert captured["team"] is team.ANALYST_TEAM
    prompt = captured["prompt"]
    assert "analyze NVDA" in prompt  # task
    assert "hi there" in prompt  # history folded in
    assert "momentum" in prompt  # skills folded in


def test_orchestrator_prompt_routes_to_relevant_analysts():
    prompt = team.ORCHESTRATOR_INSTRUCTIONS
    assert "only the analysts relevant" in prompt
    assert "market_analyst" in prompt
    assert "Wait for every selected analyst" in prompt


def test_research_and_validation_team_skeletons_have_no_subagents():
    for spec in (team.RESEARCH_TEAM, team.VALIDATION_TEAM):
        assert list(spec.subagents) == []
        assert spec.orchestrator_instructions
