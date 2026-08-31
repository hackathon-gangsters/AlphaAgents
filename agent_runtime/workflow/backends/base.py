"""Backend-agnostic team model and the pluggable agent-backend interface.

This module is the single source of truth for *what* a team is, independent of
*which* SDK runs it.  A team is an orchestrator plus a list of subagents; each
subagent declares neutral :class:`Capability` values (e.g. web search / URL
reading) that every backend maps onto its own concrete tools.

Backends implement :class:`AgentBackend` and are selected at runtime by the
``AGENT_BACKEND`` env var (see ``agent_runtime.workflow.backends.get_backend``).
Keeping this module free of any SDK import lets the factory import a single
backend lazily, so an OpenAI-only deployment never imports ``google.antigravity``
and vice-versa.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


class AgentConfigurationError(RuntimeError):
    """A backend could not register a declared agent tool."""

    def __init__(self, tool_name: str, error: Exception) -> None:
        super().__init__(f"could not configure tool {tool_name!r}: {error}")
        self.tool_name = tool_name
        self.error = error


class Capability(str, Enum):
    """Backend-neutral subagent capability.

    Each backend maps these onto its own tools:
    Antigravity -> ``types.BuiltinTools``; OpenAI -> ``langchain`` web tools.
    """

    SEARCH_WEB = "search_web"
    READ_URL = "read_url"


class ReasoningEffort(str, Enum):
    """Backend-neutral reasoning budget for a direct agent call."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


# Default web toolset for a subagent that does not override its capabilities.
DEFAULT_CAPABILITIES: frozenset[Capability] = frozenset(
    {Capability.SEARCH_WEB, Capability.READ_URL}
)


@dataclass(frozen=True)
class SubagentSpec:
    """One declarative subagent, described independently of any SDK.

    ``capabilities`` are neutral :class:`Capability` values a backend resolves to
    its own built-in tools.  ``custom_tools`` are plain callables (already usable
    by both the Antigravity SDK and ``langchain``) for deterministic tools.
    """

    name: str
    description: str
    instructions: str
    capabilities: frozenset[Capability] = field(
        default_factory=lambda: frozenset(DEFAULT_CAPABILITIES)
    )
    custom_tools: Sequence[Callable[..., Any]] = field(default_factory=tuple)


@dataclass(frozen=True)
class TeamSpec:
    """An orchestrator plus its subagents — the neutral unit a backend runs."""

    orchestrator_instructions: str
    subagents: Sequence[SubagentSpec]


@dataclass(frozen=True)
class DirectAgentSpec:
    """One directly invoked agent with deterministic tools and typed output.

    Research and Validation agents use this shape instead of an orchestrator
    team.  Keeping the specification neutral lets those workflows use either
    the OpenAI-compatible backend or the Antigravity adapter.
    """

    instructions: str
    custom_tools: Sequence[Callable[..., Any]] = field(default_factory=tuple)
    response_model: type[BaseModel] | None = None
    reasoning_effort: ReasoningEffort | None = None

    @property
    def tools(self) -> Sequence[Callable[..., Any]]:
        """Compatibility alias used by workflow tests and diagnostics."""
        return self.custom_tools


@runtime_checkable
class AgentBackend(Protocol):
    """The pluggable seam every agent SDK adapter implements."""

    async def run(self, team: TeamSpec, prompt: str) -> str:
        """Execute ``team`` against ``prompt`` and return the final answer."""
        ...

    async def run_direct(self, agent: DirectAgentSpec, prompt: str) -> str:
        """Execute one directly invoked agent and return its final answer."""
        ...
