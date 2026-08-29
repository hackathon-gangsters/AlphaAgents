"""Tests for the Antigravity backend (config assembly + mocked Agent run)."""

from __future__ import annotations

from google.antigravity import types

from agent_runtime.config import SKILLS_DIR
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.backends import Capability, SubagentSpec, TeamSpec
from agent_runtime.workflow.backends import antigravity_backend as ab


def test_build_config_maps_capabilities_to_builtin_tools():
    team = TeamSpec("orchestrate", [SubagentSpec("news", "desc", "instr")])
    cfg = ab.build_config(team)
    sub = cfg.subagents[0]
    assert sub.capabilities.enabled_tools == [
        types.BuiltinTools.SEARCH_WEB,
        types.BuiltinTools.READ_URL_CONTENT,
    ]
    assert sub.tools == []


def test_build_config_custom_tools_and_no_web():
    def market_tool(symbol: str) -> dict:
        return {"symbol": symbol}

    team = TeamSpec(
        "orchestrate",
        [
            SubagentSpec(
                "market",
                "desc",
                "instr",
                capabilities=frozenset(),
                custom_tools=(market_tool,),
            )
        ],
    )
    sub = ab.build_config(team).subagents[0]
    assert sub.capabilities.enabled_tools == []
    assert sub.tools == [market_tool]


def test_build_config_derives_allowed_subagents_and_skills():
    team = TeamSpec(
        "orchestrate",
        [SubagentSpec(n, "d", "i") for n in ("a", "b", "c")],
    )
    cfg = ab.build_config(team)
    assert [s.name for s in cfg.subagents] == ["a", "b", "c"]
    assert cfg.capabilities.allowed_subagents == ["a", "b", "c"]
    assert cfg.capabilities.enable_subagents is True
    assert cfg.skills_paths == [SKILLS_DIR]
    assert cfg.hooks == ab.TRACE_HOOKS


def test_build_config_custom_skills_paths():
    team = TeamSpec("o", [SubagentSpec("a", "d", "i")])
    cfg = ab.build_config(team, skills_paths=["/x"])
    assert cfg.skills_paths == ["/x"]


async def test_antigravity_backend_streams_and_returns_text(monkeypatch):
    captured: dict = {}
    emitted: list = []

    class _FakeResp:
        @property
        def chunks(self):
            async def _gen():
                yield types.Thought(step_index=0, text="thinking")
                yield types.Text(step_index=0, text="OUT")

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

    monkeypatch.setattr(ab, "Agent", _FakeAgent)
    monkeypatch.setattr(trace_client, "emit", _fake_emit)

    team = TeamSpec("o", [SubagentSpec("a", "d", "i")])
    out = await ab.AntigravityBackend().run(team, "hello")

    assert out == "OUT"  # aggregated from Text chunks
    assert captured["prompt"] == "hello"
    assert emitted == ["thought", "text"]  # streamed as trace events


def test_capability_tools_cover_all_capabilities():
    # Every neutral Capability maps to a concrete Antigravity built-in tool.
    assert set(ab._CAPABILITY_TOOLS) == set(Capability)


# --- Trace hooks (relocated from trace_client) -------------------------------


class _Call:
    def __init__(self, name, args=None):
        self.name = name
        self.args = args or {}


class _Result:
    def __init__(self, name, result=""):
        self.name = name
        self.result = result


def test_tool_call_event_maps_normal_tool():
    ev = ab._tool_call_event(_Call("search_web", {"q": "NVDA"}))
    assert ev.kind == "tool_call"
    assert ev.name == "search_web"


def test_tool_call_event_maps_subagent_start():
    ev = ab._tool_call_event(
        _Call(
            types.BuiltinTools.START_SUBAGENT.value, {"name": "news_sentiment_analyst"}
        )
    )
    assert ev.kind == "subagent_start"
    assert ev.name == "news_sentiment_analyst"


def test_tool_result_event_maps_subagent_end():
    ev = ab._tool_result_event(
        _Result(types.BuiltinTools.START_SUBAGENT.value, "bullish")
    )
    assert ev.kind == "subagent_end"


def test_tool_result_event_maps_tool_result():
    ev = ab._tool_result_event(_Result("search_web", "some results"))
    assert ev.kind == "tool_result"
    assert ev.name == "search_web"


def test_trace_hooks_registered():
    assert len(ab.TRACE_HOOKS) == 2
