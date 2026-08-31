"""Google Antigravity agent backend.

Runs a neutral :class:`TeamSpec` through the Antigravity SDK.  This is the
default backend and is used for Gemini models.  It maps neutral
:class:`Capability` values onto Antigravity ``BuiltinTools``, assembles the
orchestrator ``LocalAgentConfig``, and streams thought/text plus tool/subagent
activity to the neutral ``trace_client.emit`` seam via native SDK hooks.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from functools import wraps
from inspect import iscoroutinefunction, signature
from typing import Any, get_type_hints

from google.antigravity import Agent, LocalAgentConfig, types
from google.antigravity.hooks import hooks
from google.antigravity.tools.tool_runner import ToolWithSchema
from pydantic import BaseModel, TypeAdapter
from requests.exceptions import ChunkedEncodingError

from agent_runtime import config
from agent_runtime.config import SKILLS_DIR
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.backends.base import (
    Capability,
    DirectAgentSpec,
    ReasoningEffort,
    SubagentSpec,
    TeamSpec,
)

# Neutral capability -> Antigravity built-in tool.
_CAPABILITY_TOOLS: dict[Capability, types.BuiltinTools] = {
    Capability.SEARCH_WEB: types.BuiltinTools.SEARCH_WEB,
    Capability.READ_URL: types.BuiltinTools.READ_URL_CONTENT,
}

_START_SUBAGENT = types.BuiltinTools.START_SUBAGENT.value

# A stream can be interrupted after the provider has accepted the request but
# before the SDK receives the complete response. Retry that transport boundary
# once; the workflow-level typed-response repair remains responsible for any
# later invocation or schema failure.
_MAX_STREAM_RETRIES = 1
_STREAM_RETRY_INITIAL_DELAY_SECONDS = 1.0


# --- Trace hooks (Antigravity-specific; emit neutral TraceEvents) ------------


def _tool_call_event(data: types.ToolCall) -> TraceEvent:
    if data.name == _START_SUBAGENT:
        name = data.args.get("name") if isinstance(data.args, dict) else None
        return TraceEvent(
            kind="subagent_start", name=name, text=trace_client.truncate(data.args)
        )
    return TraceEvent(
        kind="tool_call", name=data.name, text=trace_client.truncate(data.args)
    )


def _tool_result_event(data: types.ToolResult) -> TraceEvent:
    kind = "subagent_end" if data.name == _START_SUBAGENT else "tool_result"
    return TraceEvent(
        kind=kind, name=data.name, text=trace_client.truncate(data.result, 2000)
    )


@hooks.pre_tool_call_decide
async def _on_tool_call(data: types.ToolCall) -> types.HookResult:
    await trace_client.emit(_tool_call_event(data))
    return types.HookResult(allow=True)


@hooks.post_tool_call
async def _on_tool_result(data: types.ToolResult) -> None:
    await trace_client.emit(_tool_result_event(data))


TRACE_HOOKS = [_on_tool_call, _on_tool_result]


# --- Config assembly ----------------------------------------------------------


def _subagent_config(spec: SubagentSpec) -> types.SubagentConfig:
    enabled = [_CAPABILITY_TOOLS[c] for c in Capability if c in spec.capabilities]
    return types.SubagentConfig(
        name=spec.name,
        description=spec.description,
        system_instructions=spec.instructions,
        capabilities=types.SubagentCapabilities(enabled_tools=enabled),
        tools=list(spec.custom_tools),
    )


def _model_backend_kwargs(
    reasoning_effort: ReasoningEffort | None = None,
) -> dict[str, Any]:
    """Return Vertex configuration when Antigravity is using Vertex AI."""
    if not config.USE_VERTEX:
        return {}
    if reasoning_effort is not None:
        return {
            "model": types.ModelTarget(
                name=config.VERTEX_MODEL,
                types=[types.ModelType.TEXT],
                endpoint=types.VertexEndpoint(
                    project=config.GCP_PROJECT,
                    location=config.GCP_LOCATION,
                    options=types.GeminiModelOptions(
                        thinking_level=types.ThinkingLevel(reasoning_effort.value)
                    ),
                ),
            )
        }
    return {
        "vertex": True,
        "project": config.GCP_PROJECT,
        "location": config.GCP_LOCATION,
        "model": config.VERTEX_MODEL,
    }


def build_config(
    team: TeamSpec,
    skills_paths: list[str] | None = None,
    hooks: list | None = None,
) -> LocalAgentConfig:
    """Assemble an orchestrator ``LocalAgentConfig`` from a neutral team."""
    return LocalAgentConfig(
        system_instructions=team.orchestrator_instructions,
        subagents=[_subagent_config(s) for s in team.subagents],
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            allowed_subagents=[s.name for s in team.subagents],
        ),
        skills_paths=skills_paths or [SKILLS_DIR],
        hooks=hooks if hooks is not None else TRACE_HOOKS,
        **_model_backend_kwargs(),
    )


def build_direct_config(agent: DirectAgentSpec) -> LocalAgentConfig:
    """Build an Antigravity config for one backend-neutral direct agent."""
    return LocalAgentConfig(
        system_instructions=agent.instructions,
        capabilities=types.CapabilitiesConfig(
            enable_subagents=False,
            enabled_tools=[],
        ),
        tools=[_copy_safe_custom_tool(tool) for tool in agent.custom_tools],
        response_schema=agent.response_model,
        skills_paths=[],
        hooks=TRACE_HOOKS,
        **_model_backend_kwargs(agent.reasoning_effort),
    )


def _copy_safe_custom_tool(tool: Callable[..., Any]) -> ToolWithSchema:
    """Keep a stateful tool's owner shared across SDK config deep copies."""
    if iscoroutinefunction(tool):

        @wraps(tool)
        async def async_tool(*args: Any, **kwargs: Any) -> Any:
            return await tool(*args, **kwargs)

        _resolve_tool_annotations(async_tool, tool)
        return _tool_with_schema(async_tool)

    @wraps(tool)
    def sync_tool(*args: Any, **kwargs: Any) -> Any:
        return tool(*args, **kwargs)

    _resolve_tool_annotations(sync_tool, tool)
    return _tool_with_schema(sync_tool)


def _resolve_tool_annotations(
    wrapper: Callable[..., Any], tool: Callable[..., Any]
) -> None:
    """Attach source-module annotations for SDK function-schema generation."""
    try:
        resolved_hints = get_type_hints(tool)
    except (NameError, TypeError):
        return

    original_signature = signature(tool)
    wrapper.__annotations__ = resolved_hints
    wrapper.__signature__ = original_signature.replace(
        parameters=[
            parameter.replace(annotation=resolved_hints.get(name, parameter.annotation))
            for name, parameter in original_signature.parameters.items()
        ],
        return_annotation=resolved_hints.get(
            "return", original_signature.return_annotation
        ),
    )


def _tool_with_schema(tool: Callable[..., Any]) -> ToolWithSchema:
    """Attach an explicit JSON schema instead of SDK callable inference."""
    tool_signature = signature(tool)
    hints = get_type_hints(tool)
    properties: dict[str, object] = {}
    required: list[str] = []
    definitions: dict[str, object] = {}
    for name, parameter in tool_signature.parameters.items():
        if parameter.kind.name in {"VAR_POSITIONAL", "VAR_KEYWORD"}:
            continue
        annotation = hints.get(name, parameter.annotation)
        parameter_schema = TypeAdapter(annotation).json_schema()
        definitions.update(parameter_schema.pop("$defs", {}))
        properties[name] = parameter_schema
        if parameter.default is parameter.empty:
            required.append(name)

    schema: dict[str, object] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    if definitions:
        schema["$defs"] = definitions
    wrapped = ToolWithSchema(tool, schema)
    wrapped.__signature__ = tool_signature
    wrapped.__annotations__ = tool.__annotations__
    return wrapped


class AntigravityBackend:
    """Runs a team through the Google Antigravity SDK."""

    async def run(self, team: TeamSpec, prompt: str) -> str:
        return await self._run_config(build_config(team), prompt)

    async def run_direct(self, agent: DirectAgentSpec, prompt: str) -> str:
        return await self._run_config(
            build_direct_config(agent),
            prompt,
            prefer_structured_output=agent.response_model is not None,
        )

    async def _run_config(
        self,
        config: LocalAgentConfig,
        prompt: str,
        *,
        prefer_structured_output: bool = False,
    ) -> str:
        for attempt in range(_MAX_STREAM_RETRIES + 1):
            try:
                return await self._run_config_once(
                    config,
                    prompt,
                    prefer_structured_output=prefer_structured_output,
                )
            except ChunkedEncodingError:
                if attempt == _MAX_STREAM_RETRIES:
                    raise
                await asyncio.sleep(_STREAM_RETRY_INITIAL_DELAY_SECONDS * (2**attempt))

        raise AssertionError("unreachable")

    async def _run_config_once(
        self,
        config: LocalAgentConfig,
        prompt: str,
        *,
        prefer_structured_output: bool,
    ) -> str:
        parts: list[str] = []
        async with Agent(config) as agent:
            response = await agent.chat(prompt)
            async for chunk in response.chunks:
                if isinstance(chunk, types.Thought):
                    await trace_client.emit(TraceEvent(kind="thought", text=chunk.text))
                elif isinstance(chunk, types.Text):
                    parts.append(chunk.text)
                    if not prefer_structured_output:
                        await trace_client.emit(
                            TraceEvent(kind="text", text=chunk.text)
                        )

            if prefer_structured_output:
                structured = await response.structured_output()
                if structured is not None:
                    answer = _structured_output_json(structured)
                else:
                    # Keep the existing repair path available if the SDK cannot
                    # supply the finish-tool payload for a typed direct agent.
                    answer = "".join(parts)
                await trace_client.emit(TraceEvent(kind="text", text=answer))
                return answer
        return "".join(parts)


def _structured_output_json(payload: Any) -> str:
    """Serialize an SDK finish-tool payload for the neutral JSON boundary."""
    if isinstance(payload, BaseModel):
        return payload.model_dump_json()
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
