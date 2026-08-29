"""OpenAI (langchain-openai) agent backend"""

from __future__ import annotations

import json
from inspect import getdoc
from typing import Any
from uuid import UUID

from langchain_core.callbacks.base import AsyncCallbackHandler
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool, StructuredTool
from langchain_openai import ChatOpenAI

from agent_runtime.config import (
    AGENT_API_KEY,
    AGENT_BASE_URL,
    AGENT_MODEL,
    AGENT_TIMEOUT,
)
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.backends import web_tools
from agent_runtime.workflow.backends.base import (
    AgentConfigurationError,
    DirectAgentSpec,
    SubagentSpec,
    TeamSpec,
)

# Bound on tool-calling iterations per (sub)agent loop.
MAX_TOOL_ITERATIONS = 8
_SUBAGENT_PREFIX = "ask_"


class TraceCallbackHandler(AsyncCallbackHandler):
    """Emit neutral TraceEvents from langchain tool activity (hook parity)."""

    def __init__(self) -> None:
        self._names: dict[UUID | None, str] = {}

    async def on_tool_start(
        self, serialized: dict[str, Any], input_str: str, **kwargs: Any
    ) -> None:
        name = (serialized or {}).get("name", "tool")
        run_id = kwargs.get("run_id")
        self._names[run_id] = name
        is_sub = name.startswith(_SUBAGENT_PREFIX)
        await trace_client.emit(
            TraceEvent(
                kind="subagent_start" if is_sub else "tool_call",
                name=name,
                text=trace_client.truncate(input_str),
            )
        )

    async def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        name = self._names.pop(kwargs.get("run_id"), None)
        is_sub = bool(name and name.startswith(_SUBAGENT_PREFIX))
        await trace_client.emit(
            TraceEvent(
                kind="subagent_end" if is_sub else "tool_result",
                name=name,
                text=trace_client.truncate(output, 2000),
            )
        )


def _as_tool(fn: Any) -> BaseTool:
    """Wrap a plain callable as a langchain tool (pass BaseTools through)."""
    if isinstance(fn, BaseTool):
        return fn
    tool_name = getattr(fn, "__name__", type(fn).__name__)
    description = getdoc(fn) or _fallback_tool_description(tool_name)
    try:
        return StructuredTool.from_function(fn, description=description)
    except Exception as exc:  # noqa: BLE001 - normalize SDK schema failures.
        raise AgentConfigurationError(tool_name, exc) from exc


def _fallback_tool_description(tool_name: str) -> str:
    """Describe an undocumented deterministic callable for the model tool schema."""
    readable_name = tool_name.replace("_", " ")
    return f"Run the deterministic {readable_name} workflow tool."


def _tool_error_result(exc: Exception) -> str:
    """Return a bounded, model-visible tool failure without a traceback."""
    detail = trace_client.truncate(str(exc), 500)
    return f"error: {type(exc).__name__}: {detail}"


class OpenAIBackend:
    """Runs a team on an OpenAI-compatible model via langchain-openai."""

    def __init__(self, llm: Any | None = None) -> None:
        self.llm = llm or ChatOpenAI(
            api_key=AGENT_API_KEY,
            base_url=AGENT_BASE_URL,
            model=AGENT_MODEL,
            timeout=AGENT_TIMEOUT,
            max_retries=3,
        )

    async def run(self, team: TeamSpec, prompt: str) -> str:
        cfg: dict[str, Any] = {"callbacks": [TraceCallbackHandler()]}
        tools = [self._subagent_tool(s, cfg) for s in team.subagents]
        answer = await self._loop(team.orchestrator_instructions, prompt, tools, cfg)
        await trace_client.emit(TraceEvent(kind="text", text=answer))
        return answer

    async def run_direct(self, agent: DirectAgentSpec, prompt: str) -> str:
        """Run a Research or Validation agent without a parent orchestrator."""
        cfg: dict[str, Any] = {"callbacks": [TraceCallbackHandler()]}
        tools = [_as_tool(tool) for tool in agent.custom_tools]
        if agent.response_model is not None:
            prompt += (
                "\n\n## Required JSON schema\n"
                + json.dumps(agent.response_model.model_json_schema(), sort_keys=True)
                + "\nReturn only one JSON object matching this schema."
            )
        answer = await self._loop(agent.instructions, prompt, tools, cfg)
        await trace_client.emit(TraceEvent(kind="text", text=answer))
        return answer

    def _subagent_tool(self, spec: SubagentSpec, cfg: dict[str, Any]) -> BaseTool:
        """Expose one subagent as an ``ask_<name>`` delegated tool."""
        subtools = web_tools.tools_for(spec.capabilities) + [
            _as_tool(t) for t in spec.custom_tools
        ]

        async def _delegate(task: str) -> str:
            return await self._loop(spec.instructions, task, subtools, cfg)

        return StructuredTool.from_function(
            coroutine=_delegate,
            name=f"{_SUBAGENT_PREFIX}{spec.name}",
            description=spec.description,
        )

    async def _loop(
        self,
        instructions: str,
        prompt: str,
        tools: list[BaseTool],
        cfg: dict[str, Any],
    ) -> str:
        """Bounded tool-calling loop; returns the final text answer."""
        llm = self.llm.bind_tools(tools) if tools else self.llm
        tool_map = {t.name: t for t in tools}
        messages: list[Any] = [
            SystemMessage(content=instructions),
            HumanMessage(content=prompt),
        ]

        for _ in range(MAX_TOOL_ITERATIONS):
            ai: AIMessage = await llm.ainvoke(messages, config=cfg)
            messages.append(ai)
            tool_calls = getattr(ai, "tool_calls", None) or []
            if not tool_calls:
                return _text_of(ai)

            for tc in tool_calls:
                tool = tool_map.get(tc["name"])
                if tool is None:
                    result: Any = f"error: unknown tool {tc['name']}"
                else:
                    try:
                        result = await tool.ainvoke(tc.get("args", {}), config=cfg)
                    except Exception as exc:  # noqa: BLE001 - let the model repair args.
                        result = _tool_error_result(exc)
                messages.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))

        # Iteration budget exhausted — return the last assistant text we have.
        for msg in reversed(messages):
            if isinstance(msg, AIMessage):
                return _text_of(msg)
        return ""


def _text_of(message: AIMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # some providers return content blocks
        return "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    return str(content or "")
