"""Declarative agent wrapper for the Google Antigravity SDK.

Define a subagent once as a ``SubagentSpec``; ``build_team_config`` assembles the
orchestrator ``LocalAgentConfig`` (deriving ``allowed_subagents`` from the specs
so names never desync), and ``run_agent`` wraps the ``Agent`` lifecycle.

Adding a subagent = one ``SubagentSpec``.  Adding a new agent/team = new
orchestrator instructions + ``build_team_config(...)`` + ``run_agent(...)``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from google.antigravity import Agent, LocalAgentConfig, types

from agent_runtime import config
from agent_runtime.config import SKILLS_DIR
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client


def _model_backend_kwargs() -> dict[str, Any]:
    """Model-backend kwargs for ``LocalAgentConfig``.

    When Vertex AI is enabled (``USE_VERTEX``), route the SDK through the Vertex
    backend (Standard mode) using the configured project/location; auth then
    flows through Application Default Credentials. Otherwise return ``{}`` so the
    SDK falls back to its default Gemini Developer API (``GEMINI_API_KEY``).
    """
    if not config.USE_VERTEX:
        return {}
    return {
        "vertex": True,
        "project": config.GCP_PROJECT,
        "location": config.GCP_LOCATION,
    }


# Reusable tool presets.
WEB_TOOLS: tuple[types.BuiltinTools, ...] = (
    types.BuiltinTools.SEARCH_WEB,
    types.BuiltinTools.READ_URL_CONTENT,
)


@dataclass(frozen=True)
class SubagentSpec:
    """One declarative subagent. Defaults to the built-in web tools."""

    name: str
    description: str
    instructions: str
    tools: Sequence[types.BuiltinTools] = field(
        default_factory=lambda: tuple(WEB_TOOLS)
    )
    custom_tools: Sequence[Callable[..., Any]] = field(default_factory=tuple)

    def to_config(self) -> types.SubagentConfig:
        return types.SubagentConfig(
            name=self.name,
            description=self.description,
            system_instructions=self.instructions,
            capabilities=types.SubagentCapabilities(enabled_tools=list(self.tools)),
            tools=list(self.custom_tools),
        )


def build_team_config(
    orchestrator_instructions: str,
    subagents: Sequence[SubagentSpec],
    skills_paths: list[str] | None = None,
    hooks: list[Any] | None = None,
) -> LocalAgentConfig:
    """Assemble an orchestrator config from subagent specs"""
    return LocalAgentConfig(
        system_instructions=orchestrator_instructions,
        subagents=[spec.to_config() for spec in subagents],
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            allowed_subagents=[spec.name for spec in subagents],
        ),
        skills_paths=skills_paths or [SKILLS_DIR],
        hooks=hooks,
        **_model_backend_kwargs(),
    )


async def run_agent(config: LocalAgentConfig, prompt: str) -> str:
    """Run an agent, streaming thought/text tokens as trace events"""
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
