"""Tests for the declarative agent wrapper (agents.py)."""

from __future__ import annotations

import pytest

from agent_runtime.config import SKILLS_DIR
from agent_runtime.workflow import agents
from agent_runtime.workflow.agents import (
    WEB_TOOLS,
    AgentResponseValidationError,
    SubagentSpec,
    build_team_config,
    run_agent,
    run_agent_with_response_model,
)
from agent_runtime.workflow.validation.models import InvestigatorReport


def test_subagent_spec_to_config_defaults_web_tools():
    cfg = SubagentSpec("news", "desc", "instr").to_config()
    assert cfg.name == "news"
    assert cfg.description == "desc"
    assert cfg.system_instructions == "instr"
    assert cfg.capabilities.enabled_tools == list(WEB_TOOLS)
    assert cfg.tools == []


def test_subagent_spec_supports_custom_tools_without_changing_defaults():
    def market_tool(symbol: str) -> dict:
        return {"symbol": symbol}

    cfg = SubagentSpec(
        "market", "desc", "instr", tools=(), custom_tools=(market_tool,)
    ).to_config()
    assert cfg.capabilities.enabled_tools == []
    assert cfg.tools == [market_tool]


def test_build_team_config_derives_allowed_subagents():
    # Adding a third spec flows into allowed_subagents automatically.
    specs = [
        SubagentSpec("a", "da", "ia"),
        SubagentSpec("b", "db", "ib"),
        SubagentSpec("c", "dc", "ic"),
    ]
    cfg = build_team_config("orchestrate", specs)
    assert [s.name for s in cfg.subagents] == ["a", "b", "c"]
    assert cfg.capabilities.allowed_subagents == ["a", "b", "c"]
    assert cfg.capabilities.enable_subagents is True
    assert cfg.skills_paths == [SKILLS_DIR]


def test_build_team_config_custom_skills_paths():
    cfg = build_team_config("o", [SubagentSpec("a", "d", "i")], skills_paths=["/x"])
    assert cfg.skills_paths == ["/x"]


async def test_run_agent_streams_and_returns_text(monkeypatch):
    from google.antigravity import types as ag_types

    captured: dict = {}
    emitted: list = []

    class _FakeResp:
        @property
        def chunks(self):
            async def _gen():
                yield ag_types.Thought(step_index=0, text="thinking")
                yield ag_types.Text(step_index=0, text="OUT")

            return _gen()

    class _FakeAgent:
        def __init__(self, config) -> None:
            captured["config"] = config

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def chat(self, prompt: str):
            captured["prompt"] = prompt
            return _FakeResp()

    async def _fake_emit(event):
        emitted.append(event.kind)

    monkeypatch.setattr(agents, "Agent", _FakeAgent)
    monkeypatch.setattr(agents.trace_client, "emit", _fake_emit)

    out = await run_agent(
        build_team_config("o", [SubagentSpec("a", "d", "i")]), "hello"
    )
    assert out == "OUT"  # aggregated from Text chunks
    assert captured["prompt"] == "hello"
    assert emitted == ["thought", "text"]  # streamed as trace events


async def test_run_agent_with_response_model_retries_invalid_investigator_report(
    monkeypatch,
):
    responses = iter(
        [
            '{"investigator":"risk"}',
            """{
                "investigator": "risk",
                "conclusions": [
                    {"conclusion_id": "risk_01", "text": "Drawdown was material.", "importance": "primary", "evidence_refs": ["risk.metrics.max_drawdown_pct"]},
                    {"conclusion_id": "risk_02", "text": "Volatility was elevated.", "importance": "supporting", "evidence_refs": ["risk.metrics.annualized_volatility_pct"]}
                ]
            }""",
        ]
    )
    prompts: list[str] = []

    async def _fake_run_agent(config, prompt):
        del config
        prompts.append(prompt)
        return next(responses)

    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)
    report = await run_agent_with_response_model(
        build_team_config("o", [SubagentSpec("a", "d", "i")]),
        "Return an InvestigatorReport as JSON.",
        InvestigatorReport,
    )

    assert report.investigator == "risk"
    assert len(prompts) == 2
    assert "previous final response was invalid" in prompts[1]


async def test_run_agent_with_response_model_exhausts_its_own_repair_budget(
    monkeypatch,
):
    async def _fake_run_agent(config, prompt):
        del config, prompt
        return "not json"

    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)
    with pytest.raises(AgentResponseValidationError) as exc:
        await run_agent_with_response_model(
            build_team_config("o", [SubagentSpec("a", "d", "i")]),
            "Return an InvestigatorReport as JSON.",
            InvestigatorReport,
        )
    assert exc.value.attempts == 2
