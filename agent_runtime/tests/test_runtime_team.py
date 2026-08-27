"""Tests for the Antigravity analyst team (mocked Agent — no network/Gemini)."""

from __future__ import annotations

from google.antigravity import types

from agent_runtime.config import SKILLS_DIR
from agent_runtime.models import Message
from agent_runtime.workflow import agents, team
from agent_runtime.workflow.prompts import FUNDAMENTAL_INSTRUCTIONS, NEWS_INSTRUCTIONS
from agent_runtime.workflow.validation.team import ValidationTeamContext


class _FakeResponse:
    def __init__(self, text: str) -> None:
        self._text = text

    @property
    def chunks(self):
        text = self._text

        async def _gen():
            yield types.Text(step_index=0, text=text)

        return _gen()


class _FakeAgent:
    """Async-context-manager stand-in for google.antigravity.Agent."""

    captured: dict = {}

    def __init__(self, config) -> None:
        _FakeAgent.captured["config"] = config

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def chat(self, prompt: str):
        _FakeAgent.captured["prompt"] = prompt
        return _FakeResponse("FINAL ANSWER")


async def test_run_team_returns_answer(monkeypatch):
    _FakeAgent.captured = {}
    monkeypatch.setattr(agents, "Agent", _FakeAgent)  # Agent lives in agents.py now

    out = await team.run_team(
        "analyze NVDA",
        [Message(role="user", content="hi there")],
        ["momentum"],
    )
    assert out == "FINAL ANSWER"

    cfg = _FakeAgent.captured["config"]
    subagents = {sub.name: sub for sub in cfg.subagents}
    assert set(subagents) == {
        "news_sentiment_analyst",
        "fundamental_analyst",
        "market_analyst",
    }
    # Existing analysts retain their original instructions and web tools.
    assert subagents["news_sentiment_analyst"].system_instructions == NEWS_INSTRUCTIONS
    assert (
        subagents["fundamental_analyst"].system_instructions == FUNDAMENTAL_INSTRUCTIONS
    )
    for name in ("news_sentiment_analyst", "fundamental_analyst"):
        sub = subagents[name]
        assert sub.capabilities.enabled_tools == [
            types.BuiltinTools.SEARCH_WEB,
            types.BuiltinTools.READ_URL_CONTENT,
        ]
        assert sub.tools == []
    market = subagents["market_analyst"]
    assert market.capabilities.enabled_tools == []
    assert {tool.__name__ for tool in market.tools} == {
        "get_market_snapshot",
        "calculate_market_metrics",
    }
    # Orchestrator may only spawn registered analysts; skills are wired.
    assert cfg.capabilities.enable_subagents is True
    assert set(cfg.capabilities.allowed_subagents) == set(subagents)
    assert cfg.skills_paths == [SKILLS_DIR]

    prompt = _FakeAgent.captured["prompt"]
    assert "analyze NVDA" in prompt  # task
    assert "hi there" in prompt  # history folded in
    assert "momentum" in prompt  # skills folded in


def test_orchestrator_prompt_routes_to_relevant_analysts():
    prompt = team.ORCHESTRATOR_INSTRUCTIONS
    assert "only the analysts relevant" in prompt
    assert "market_analyst" in prompt
    assert "Wait for every selected analyst" in prompt


def test_research_team_remains_empty_and_validation_team_is_job_bound():
    research = team.build_research_team_config()
    validation = team.build_validation_team_config(ValidationTeamContext())

    assert research.subagents == []
    assert research.capabilities.enable_subagents is True
    assert research.capabilities.allowed_subagents == []

    assert {subagent.name for subagent in validation.subagents} == {
        "experiment_planner",
        "performance_investigator",
        "risk_investigator",
        "robustness_investigator",
    }
    assert validation.capabilities.enable_subagents is True
    assert validation.capabilities.allowed_subagents == [
        "experiment_planner",
        "performance_investigator",
        "risk_investigator",
        "robustness_investigator",
    ]
    assert all(
        subagent.capabilities.enabled_tools == [] for subagent in validation.subagents
    )
    assert validation.capabilities.enabled_tools == [types.BuiltinTools.START_SUBAGENT]
    assert validation.skills_paths == []
