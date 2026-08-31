"""Pluggable agent-backend package.

Public surface for the rest of the runtime: the neutral team model
(:class:`Capability`, :class:`SubagentSpec`, :class:`TeamSpec`), the backend
interface (:class:`AgentBackend`), and the :func:`get_backend` factory that
returns the concrete backend selected by ``AGENT_BACKEND``.

Concrete backends are imported **lazily** inside :func:`get_backend` so that an
OpenAI-only deployment never imports ``google.antigravity`` (and an
Antigravity-only deployment never imports ``langchain-openai``).
"""

from __future__ import annotations

from agent_runtime.config import AGENT_BACKEND, AgentBackend
from agent_runtime.workflow.backends.base import (
    DEFAULT_CAPABILITIES,
    Capability,
    DirectAgentSpec,
    ReasoningEffort,
    SubagentSpec,
    TeamSpec,
)
from agent_runtime.workflow.backends.base import AgentBackend as AgentBackendProtocol

__all__ = [
    "AgentBackend",
    "AgentBackendProtocol",
    "Capability",
    "DEFAULT_CAPABILITIES",
    "DirectAgentSpec",
    "ReasoningEffort",
    "SubagentSpec",
    "TeamSpec",
    "get_backend",
]


def get_backend(backend: AgentBackend | None = None) -> AgentBackendProtocol:
    """Return the agent backend selected by ``AGENT_BACKEND`` (or ``backend``).

    Imports the chosen backend lazily so only one SDK is loaded per process.
    """
    selected = backend or AGENT_BACKEND
    if selected is AgentBackend.OPENAI:
        from agent_runtime.workflow.backends.openai_backend import OpenAIBackend

        return OpenAIBackend()

    from agent_runtime.workflow.backends.antigravity_backend import AntigravityBackend

    return AntigravityBackend()
