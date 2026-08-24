"""Tests for the Antigravity analyst team (mocked Agent — no network/Gemini)."""

from __future__ import annotations

from google.antigravity import types

from agent_runtime.config import SKILLS_DIR
from agent_runtime.models import Message
from agent_runtime.workflow import agents, team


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
    names = {s.name for s in cfg.subagents}
    assert names == {"news_sentiment_analyst", "fundamental_analyst"}
    # Each analyst is restricted to the built-in web tools.
    for sub in cfg.subagents:
        assert sub.capabilities.enabled_tools == [
            types.BuiltinTools.SEARCH_WEB,
            types.BuiltinTools.READ_URL_CONTENT,
        ]
    # Orchestrator may only spawn the two analysts; skills are wired.
    assert cfg.capabilities.enable_subagents is True
    assert set(cfg.capabilities.allowed_subagents) == names
    assert cfg.skills_paths == [SKILLS_DIR]

    prompt = _FakeAgent.captured["prompt"]
    assert "analyze NVDA" in prompt  # task
    assert "hi there" in prompt  # history folded in
    assert "momentum" in prompt  # skills folded in
