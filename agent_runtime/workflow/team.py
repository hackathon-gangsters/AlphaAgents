"""Analyst Team entrypoint (backend-agnostic).

Research and Validation invoke their own backend-neutral direct agents
directly (see ``workflow.research`` and ``workflow.validation``); this module
wires the Analyst Team's typed report bundle for ``workflow.base``. The
concrete SDK is selected by ``AGENT_BACKEND`` through ``get_backend()``.
"""

from __future__ import annotations

from agent_runtime.models import Message
from agent_runtime.workflow.analyst.schema import AnalystTeamBundle
from agent_runtime.workflow.analyst.team import run_analyst_team

__all__ = ["run_analysis_team"]


async def run_analysis_team(
    message: str, history: list[Message], skills: list[str]
) -> AnalystTeamBundle:
    """Select the relevant analysts, run them in parallel, and return the bundle."""
    return await run_analyst_team(message, history, skills)
