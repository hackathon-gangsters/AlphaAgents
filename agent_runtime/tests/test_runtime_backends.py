"""Tests for the pluggable agent-backend layer (factory + both backends)."""

from __future__ import annotations

from langchain_core.messages import AIMessage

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
from agent_runtime.workflow.backends.openai_backend import OpenAIBackend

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

    def bind_tools(self, tools):  # noqa: ANN001 - test double
        return self

    async def ainvoke(self, messages, config=None):  # noqa: ANN001 - test double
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
