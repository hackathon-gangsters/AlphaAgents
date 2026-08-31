"""Tests for backend-neutral direct agents and the Antigravity adapter."""

from __future__ import annotations

import json
from copy import deepcopy
from inspect import signature
from threading import RLock
from typing import get_type_hints

import pytest
from google.antigravity import Agent, types
from google.antigravity.connections.local.local_connection import callable_to_tool_proto
from google.antigravity.tools.tool_runner import ToolRunner
from pydantic import BaseModel
from requests.exceptions import ChunkedEncodingError

from agent_runtime.config import SKILLS_DIR
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import agents, trace_client
from agent_runtime.workflow.agents import (
    AgentInvocationError,
    AgentResponseValidationError,
    build_direct_agent_config,
    parse_agent_response,
    run_agent_with_response_model,
)
from agent_runtime.workflow.analyst.schema import AnalystReport
from agent_runtime.workflow.backends import (
    Capability,
    ReasoningEffort,
    SubagentSpec,
    TeamSpec,
)
from agent_runtime.workflow.backends import antigravity_backend as ab
from agent_runtime.workflow.backends.base import AgentConfigurationError
from agent_runtime.workflow.research.models import ThesisResearchResult
from agent_runtime.workflow.validation.models import InvestigatorReport


class _IncrementRequest(BaseModel):
    amount: int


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


def test_vertex_direct_config_applies_bounded_reasoning_effort(monkeypatch):
    monkeypatch.setattr(ab.config, "USE_VERTEX", True)
    monkeypatch.setattr(ab.config, "GCP_PROJECT", "test-project")
    monkeypatch.setattr(ab.config, "GCP_LOCATION", "global")
    monkeypatch.setattr(ab.config, "VERTEX_MODEL", "gemini-3.6-flash")

    spec = build_direct_agent_config(
        "return a strategy",
        reasoning_effort=ReasoningEffort.LOW,
    )
    cfg = ab.build_direct_config(spec)

    text_model = next(
        model for model in cfg.models if types.ModelType.TEXT in model.types
    )
    assert text_model.name == "gemini-3.6-flash"
    assert text_model.endpoint.location == "global"
    assert text_model.endpoint.options.thinking_level is types.ThinkingLevel.LOW


async def test_direct_custom_tool_survives_antigravity_config_deepcopy():
    class ToolOwner:
        def __init__(self) -> None:
            self.lock = RLock()
            self.value = 0

        def increment(self, request: _IncrementRequest) -> dict[str, int]:
            with self.lock:
                self.value += request.amount
                return {"value": self.value}

    owner = ToolOwner()
    spec = build_direct_agent_config("tool test", custom_tools=(owner.increment,))
    config = ab.build_direct_config(spec)
    copied = deepcopy(config)
    Agent(config)

    tool = config.tools[0]
    assert copied.tools[0].fn is tool.fn
    assert tool.__name__ == "increment"
    assert list(signature(tool).parameters) == list(
        signature(owner.increment).parameters
    )
    assert get_type_hints(tool) == get_type_hints(owner.increment)

    tool_schema = json.loads(callable_to_tool_proto(tool).parameters_json_schema)
    assert tool_schema["properties"]["request"]["type"] == "object"
    assert tool_schema["required"] == ["request"]

    result = await ToolRunner(copied.tools).execute("increment", request={"amount": 3})
    assert result == {"value": 3}
    assert owner.value == 3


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

    assert out == "OUT"
    assert captured["prompt"] == "hello"
    assert emitted == ["thought", "text"]


async def test_antigravity_backend_retries_interrupted_response_stream(monkeypatch):
    chat_calls = 0
    delays: list[float] = []

    class _FakeResp:
        def __init__(self, should_fail: bool) -> None:
            self._should_fail = should_fail

        @property
        def chunks(self):
            async def _gen():
                if self._should_fail:
                    raise ChunkedEncodingError("Response ended prematurely")
                yield types.Text(step_index=0, text="recovered")

            return _gen()

    class _FakeAgent:
        def __init__(self, config) -> None:
            del config

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def chat(self, prompt: str):
            nonlocal chat_calls
            del prompt
            chat_calls += 1
            return _FakeResp(should_fail=chat_calls == 1)

    async def _fake_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr(ab, "Agent", _FakeAgent)
    monkeypatch.setattr(ab.asyncio, "sleep", _fake_sleep)

    result = await ab.AntigravityBackend().run(TeamSpec("o", []), "hello")

    assert result == "recovered"
    assert chat_calls == 2
    assert delays == [1.0]


async def test_antigravity_backend_bounds_interrupted_stream_retries(monkeypatch):
    chat_calls = 0

    class _FakeResp:
        @property
        def chunks(self):
            async def _gen():
                raise ChunkedEncodingError("Response ended prematurely")
                yield  # pragma: no cover - makes this an async generator.

            return _gen()

    class _FakeAgent:
        def __init__(self, config) -> None:
            del config

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def chat(self, prompt: str):
            nonlocal chat_calls
            del prompt
            chat_calls += 1
            return _FakeResp()

    async def _no_sleep(delay: float) -> None:
        del delay

    monkeypatch.setattr(ab, "Agent", _FakeAgent)
    monkeypatch.setattr(ab.asyncio, "sleep", _no_sleep)

    with pytest.raises(ChunkedEncodingError, match="Response ended prematurely"):
        await ab.AntigravityBackend().run(TeamSpec("o", []), "hello")

    assert chat_calls == ab._MAX_STREAM_RETRIES + 1


@pytest.mark.parametrize(
    "structured_output",
    [
        {"status": "INSUFFICIENT_EVIDENCE", "theses": [], "limitations": []},
        ThesisResearchResult(status="INSUFFICIENT_EVIDENCE"),
    ],
    ids=["dictionary", "pydantic_model"],
)
async def test_antigravity_direct_agent_uses_structured_finish_payload(
    monkeypatch, structured_output
):
    emitted: list[TraceEvent] = []

    class _FakeResp:
        @property
        def chunks(self):
            async def _gen():
                yield types.Text(step_index=0, text="Finished")

            return _gen()

        async def structured_output(self):
            return structured_output

    class _FakeAgent:
        def __init__(self, config) -> None:
            del config

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def chat(self, prompt: str):
            del prompt
            return _FakeResp()

    async def _fake_emit(event):
        emitted.append(event)

    monkeypatch.setattr(ab, "Agent", _FakeAgent)
    monkeypatch.setattr(trace_client, "emit", _fake_emit)

    answer = await ab.AntigravityBackend().run_direct(
        build_direct_agent_config(
            "return a thesis result", response_model=ThesisResearchResult
        ),
        "research input",
    )

    parsed = ThesisResearchResult.model_validate_json(answer)
    assert parsed.status == "INSUFFICIENT_EVIDENCE"
    assert answer != "Finished"
    assert [event.text for event in emitted if event.kind == "text"] == [answer]


async def test_antigravity_direct_agent_falls_back_to_text_without_structured_output(
    monkeypatch,
):
    class _FakeResp:
        @property
        def chunks(self):
            async def _gen():
                yield types.Text(step_index=0, text="Finished")

            return _gen()

        async def structured_output(self):
            return None

    class _FakeAgent:
        def __init__(self, config) -> None:
            del config

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def chat(self, prompt: str):
            del prompt
            return _FakeResp()

    monkeypatch.setattr(ab, "Agent", _FakeAgent)

    answer = await ab.AntigravityBackend().run_direct(
        build_direct_agent_config(
            "return a thesis result", response_model=ThesisResearchResult
        ),
        "research input",
    )

    assert answer == "Finished"


async def test_direct_agent_dispatches_to_selected_backend(monkeypatch):
    captured: dict = {}

    class _FakeBackend:
        async def run_direct(self, spec, prompt):
            captured.update(spec=spec, prompt=prompt)
            return "{}"

    monkeypatch.setattr(agents, "get_backend", lambda: _FakeBackend())
    spec = build_direct_agent_config("typed instructions")

    assert await agents.run_agent(spec, "typed prompt") == "{}"
    assert captured == {"spec": spec, "prompt": "typed prompt"}


@pytest.mark.parametrize(
    "raw_response",
    [
        '{"analyst":"macro","findings":[],"limitations":[]}</answer>',
        '<answer>{"analyst":"macro","findings":[],"limitations":[]}</answer>',
        (
            '{"$schema":"https://json-schema.org/draft/2020-12/schema",'
            '"type":"object"}\n'
            '{"analyst":"macro","findings":[],"limitations":[]}'
        ),
    ],
)
def test_parse_agent_response_recovers_valid_report_object(raw_response: str):
    report = parse_agent_response(raw_response, AnalystReport)

    assert report.analyst == "macro"
    assert report.findings == []


async def test_run_agent_with_response_model_retries_invalid_investigator_report(
    monkeypatch,
):
    responses = iter(
        [
            '{"investigator":"risk"}',
            """{
                "investigator": "risk",
                "conclusions": [
                    {"conclusion_id": "risk_01", "text": "Drawdown was material.", "evidence_refs": ["risk.metrics.max_drawdown_pct"]},
                    {"conclusion_id": "risk_02", "text": "Volatility was elevated.", "evidence_refs": ["risk.metrics.annualized_volatility_pct"]}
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
        build_direct_agent_config("risk investigator"),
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
            build_direct_agent_config("risk investigator"),
            "Return an InvestigatorReport as JSON.",
            InvestigatorReport,
        )
    assert exc.value.attempts == 2


async def test_agent_configuration_errors_do_not_consume_response_repairs(monkeypatch):
    calls = 0

    async def _fake_run_agent(config, prompt):
        nonlocal calls
        del config, prompt
        calls += 1
        raise AgentConfigurationError("broken_tool", TypeError("bad schema"))

    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)

    with pytest.raises(AgentConfigurationError, match="broken_tool"):
        await run_agent_with_response_model(
            build_direct_agent_config("risk investigator"),
            "Return an InvestigatorReport as JSON.",
            InvestigatorReport,
        )

    assert calls == 1


async def test_agent_invocation_errors_are_not_repeated_as_response_repairs(
    monkeypatch,
):
    calls = 0

    async def _fake_run_agent(config, prompt):
        nonlocal calls
        del config, prompt
        calls += 1
        raise TimeoutError("provider unavailable")

    monkeypatch.setattr(agents, "run_agent", _fake_run_agent)

    with pytest.raises(AgentInvocationError) as exc:
        await run_agent_with_response_model(
            build_direct_agent_config("risk investigator"),
            "Return an InvestigatorReport as JSON.",
            InvestigatorReport,
        )

    assert exc.value.attempts == 1
    assert "TimeoutError" in exc.value.errors
    assert calls == 1


def test_capability_tools_cover_all_capabilities():
    assert set(ab._CAPABILITY_TOOLS) == set(Capability)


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
