"""Tests for the pluggable agent-backend layer (factory + both backends)."""

from __future__ import annotations

from typing import Literal

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from agent_runtime.config import AgentBackend
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.backends import (
    Capability,
    DirectAgentSpec,
    SubagentSpec,
    TeamSpec,
    get_backend,
    web_tools,
)
from agent_runtime.workflow.backends.antigravity_backend import AntigravityBackend
from agent_runtime.workflow.backends.base import AgentConfigurationError
from agent_runtime.workflow.backends.openai_backend import OpenAIBackend, _as_tool

# --- Factory -----------------------------------------------------------------


def test_factory_selects_backend_by_enum():
    assert isinstance(get_backend(AgentBackend.OPENAI), OpenAIBackend)
    assert isinstance(get_backend(AgentBackend.ANTIGRAVITY), AntigravityBackend)


def test_factory_default_is_antigravity(monkeypatch):
    import agent_runtime.workflow.backends as backends_pkg

    monkeypatch.setattr(backends_pkg, "AGENT_BACKEND", AgentBackend.ANTIGRAVITY)
    assert isinstance(get_backend(), AntigravityBackend)


# --- Capability mapping ------------------------------------------------------


def test_web_tools_for_capabilities():
    both = web_tools.tools_for(frozenset({Capability.SEARCH_WEB, Capability.READ_URL}))
    assert [t.name for t in both] == ["search_web", "read_url_content"]
    assert web_tools.tools_for(frozenset()) == []


def test_search_web_fails_soft(monkeypatch):
    class _BoomDDGS:
        def __init__(self, *a, **k):
            raise RuntimeError("no network")

    # search_web imports DDGS lazily from the ddgs module, so patch it there.
    monkeypatch.setattr("ddgs.DDGS", _BoomDDGS)
    out = web_tools.search_web.invoke({"query": "x"})
    assert out.startswith("search_web error:")


def test_read_url_content_fails_soft(monkeypatch):
    def _boom(*a, **k):
        raise RuntimeError("dns")

    monkeypatch.setattr("httpx.get", _boom)
    out = web_tools.read_url_content.invoke({"url": "http://x"})
    assert out.startswith("read_url_content error:")


# --- OpenAI backend loop -----------------------------------------------------


class _ScriptedLLM:
    """A fake ChatOpenAI: returns queued AIMessages, ignores bound tools."""

    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)
        self.calls: list[list] = []
        self.bound_tools = []

    def bind_tools(self, tools):  # noqa: ANN001 - test double
        self.bound_tools = tools
        return self

    async def ainvoke(self, messages, config=None):  # noqa: ANN001 - test double
        self.calls.append(list(messages))
        return self._responses.pop(0)


def _tool_call(name: str, args: dict, id_: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": id_, "type": "tool_call"}],
    )


async def test_openai_backend_emits_trace_and_delegates(monkeypatch):
    emitted: list = []

    async def _capture(event):
        emitted.append(event.kind)

    monkeypatch.setattr(trace_client, "emit", _capture)

    def probe_tool(note: str) -> str:
        """A deterministic subagent tool."""
        return f"probed:{note}"

    team = TeamSpec(
        orchestrator_instructions="orchestrate",
        subagents=[
            SubagentSpec(
                name="news_sentiment_analyst",
                description="news",
                instructions="be a news analyst",
                capabilities=frozenset(),
                custom_tools=(probe_tool,),
            )
        ],
    )

    # orchestrator -> ask_news ; subagent -> probe_tool ; subagent final ; orchestrator final
    llm = _ScriptedLLM(
        [
            _tool_call("ask_news_sentiment_analyst", {"task": "check NVDA"}, "a1"),
            _tool_call("probe_tool", {"note": "NVDA"}, "t1"),
            AIMessage(content="news says up"),
            AIMessage(content="FINAL ANSWER"),
        ]
    )

    out = await OpenAIBackend(llm=llm).run(team, "analyze NVDA")

    assert out == "FINAL ANSWER"
    # subagent delegation + inner tool + final text all surfaced as trace events
    assert {
        "subagent_start",
        "subagent_end",
        "tool_call",
        "tool_result",
        "text",
    } <= set(emitted)


async def test_openai_backend_returns_direct_answer_without_tools(monkeypatch):
    async def _discard(event):
        return None

    monkeypatch.setattr(trace_client, "emit", _discard)

    llm = _ScriptedLLM([AIMessage(content="direct")])
    team = TeamSpec("orchestrate", [])
    out = await OpenAIBackend(llm=llm).run(team, "hi")
    assert out == "direct"


async def test_openai_backend_runs_direct_typed_agent(monkeypatch):
    async def _discard(event):
        return None

    monkeypatch.setattr(trace_client, "emit", _discard)

    llm = _ScriptedLLM([AIMessage(content='{"answer":"direct"}')])
    spec = DirectAgentSpec(instructions="Return JSON")
    out = await OpenAIBackend(llm=llm).run_direct(spec, "analyze")

    assert out == '{"answer":"direct"}'


def test_openai_tool_adapter_describes_undocumented_callables():
    def inspect_candidate(candidate_id: str) -> str:
        return candidate_id

    tool = _as_tool(inspect_candidate)

    assert tool.description == "Run the deterministic inspect candidate workflow tool."


def test_openai_tool_adapter_names_schema_failures(monkeypatch):
    def inspect_candidate(candidate_id: str) -> str:
        return candidate_id

    def _raise(*args, **kwargs):
        del args, kwargs
        raise TypeError("unsupported annotation")

    monkeypatch.setattr("langchain_core.tools.StructuredTool.from_function", _raise)

    with pytest.raises(AgentConfigurationError, match="inspect_candidate"):
        _as_tool(inspect_candidate)


async def test_openai_backend_returns_tool_argument_errors_to_the_model(monkeypatch):
    async def _discard(event):
        return None

    monkeypatch.setattr(trace_client, "emit", _discard)

    def inspect_candidate(mode: Literal["valid"]) -> str:
        """Inspect a candidate in the one supported mode."""
        return f"inspected:{mode}"

    llm = _ScriptedLLM(
        [
            _tool_call("inspect_candidate", {"mode": "invalid"}, "bad"),
            _tool_call("inspect_candidate", {"mode": "valid"}, "good"),
            AIMessage(content="complete"),
        ]
    )
    spec = DirectAgentSpec(
        instructions="Use the inspection tool.",
        custom_tools=(inspect_candidate,),
    )

    out = await OpenAIBackend(llm=llm).run_direct(spec, "inspect")

    assert out == "complete"
    assert isinstance(llm.calls[1][-1], ToolMessage)
    assert "error: ValidationError:" in llm.calls[1][-1].content
    assert isinstance(llm.calls[2][-1], ToolMessage)
    assert llm.calls[2][-1].content == "inspected:valid"
