"""Google Antigravity agent backend.

Runs a neutral :class:`TeamSpec` through the Antigravity SDK.  This is the
default backend and is used for Gemini models.  It maps neutral
:class:`Capability` values onto Antigravity ``BuiltinTools``, assembles the
orchestrator ``LocalAgentConfig``, and streams thought/text plus tool/subagent
activity to the neutral ``trace_client.emit`` seam via native SDK hooks.
"""

from __future__ import annotations

from google.antigravity import Agent, LocalAgentConfig, types
from google.antigravity.hooks import hooks

from agent_runtime.config import SKILLS_DIR
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.backends.base import Capability, SubagentSpec, TeamSpec

# Neutral capability -> Antigravity built-in tool.
_CAPABILITY_TOOLS: dict[Capability, types.BuiltinTools] = {
    Capability.SEARCH_WEB: types.BuiltinTools.SEARCH_WEB,
    Capability.READ_URL: types.BuiltinTools.READ_URL_CONTENT,
}

_START_SUBAGENT = types.BuiltinTools.START_SUBAGENT.value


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
    )


class AntigravityBackend:
    """Runs a team through the Google Antigravity SDK."""

    async def run(self, team: TeamSpec, prompt: str) -> str:
        config = build_config(team)
        parts: list[str] = []
        async with Agent(config) as agent:
            response = await agent.chat(prompt)
            async for chunk in response.chunks:
                if isinstance(chunk, types.Thought):
                    await trace_client.emit(TraceEvent(kind="thought", text=chunk.text))
                elif isinstance(chunk, types.Text):
                    await trace_client.emit(TraceEvent(kind="text", text=chunk.text))
                    parts.append(chunk.text)
        return "".join(parts)
