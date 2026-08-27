"""Research workflow team definitions.

The Analyst Team is the only stage currently invoked by the live runtime.
The Research Team remains a future seam. Validation subagents are built per job
so their deterministic tools never escape their run context. SDK plumbing lives
in ``agents.py``.
"""

from __future__ import annotations

from google.antigravity import types

from agent_runtime.models import Message
from agent_runtime.workflow.agents import (
    SubagentSpec,
    build_team_config,
    run_agent,
)
from agent_runtime.workflow.market_tools import (
    calculate_market_metrics,
    get_market_snapshot,
)
from agent_runtime.workflow.prompts import (
    FUNDAMENTAL_INSTRUCTIONS,
    MARKET_INSTRUCTIONS,
    NEWS_INSTRUCTIONS,
    ORCHESTRATOR_INSTRUCTIONS,
    RESEARCH_ORCHESTRATOR_INSTRUCTIONS,
    VALIDATION_ORCHESTRATOR_INSTRUCTIONS,
)
from agent_runtime.workflow.trace_client import TRACE_HOOKS
from agent_runtime.workflow.validation.team import (
    ValidationTeamContext,
    build_validation_subagents,
)

# Add analyst subagents here. Their names automatically become the root
# orchestrator's allowed_subagents.
ANALYST_SUBAGENTS = [
    SubagentSpec(
        name="news_sentiment_analyst",
        description="Assesses recent news sentiment for an asset.",
        instructions=NEWS_INSTRUCTIONS,
    ),
    SubagentSpec(
        name="fundamental_analyst",
        description="Analyzes an asset's fundamentals.",
        instructions=FUNDAMENTAL_INSTRUCTIONS,
    ),
    SubagentSpec(
        name="market_analyst",
        description="Analyzes an asset's price, volume, volatility, and drawdowns.",
        instructions=MARKET_INSTRUCTIONS,
        tools=(),
        custom_tools=(get_market_snapshot, calculate_market_metrics),
    ),
]

# Future team seam. Add SubagentSpec entries when Research Team is implemented.
RESEARCH_SUBAGENTS: list[SubagentSpec] = []

# Backwards-compatible name for callers that previously imported SUBAGENTS.
SUBAGENTS = ANALYST_SUBAGENTS


def _build_prompt(message: str, history: list[Message], skills: list[str]) -> str:
    """Fold prior conversation + available skills into the orchestrator task."""
    parts: list[str] = []
    if history:
        convo = "\n".join(f"{m.role}: {m.content}" for m in history)
        parts.append(f"## Prior conversation\n{convo}")
    if skills:
        parts.append("## Available skills\n" + ", ".join(skills))
    parts.append(f"## Task\n{message}")
    return "\n\n".join(parts)


def build_analyst_team_config():
    """Build the active Analyst Team configuration."""
    return build_team_config(
        ORCHESTRATOR_INSTRUCTIONS,
        ANALYST_SUBAGENTS,
        hooks=TRACE_HOOKS,
    )


def build_research_team_config():
    """Build the Research Team skeleton; it has no subagents yet."""
    return build_team_config(
        RESEARCH_ORCHESTRATOR_INSTRUCTIONS,
        RESEARCH_SUBAGENTS,
        hooks=TRACE_HOOKS,
    )


def build_validation_team_config(
    context: ValidationTeamContext | None = None,
):
    """Build three validation investigators bound to one job-local context."""
    context = context or ValidationTeamContext()
    return build_team_config(
        VALIDATION_ORCHESTRATOR_INSTRUCTIONS,
        build_validation_subagents(context),
        skills_paths=[],
        hooks=TRACE_HOOKS,
        enabled_tools=[types.BuiltinTools.START_SUBAGENT],
    )


async def run_analyst_team(
    message: str, history: list[Message], skills: list[str]
) -> str:
    """Run the active Analyst Team and return its final answer."""
    config = build_analyst_team_config()
    return await run_agent(config, _build_prompt(message, history, skills))


async def run_research_team(evidence: str, skills: list[str]) -> str:
    """Run the Research Team skeleton against future analyst evidence."""
    config = build_research_team_config()
    return await run_agent(config, f"## Analyst evidence\n{evidence}")


async def run_validation_team(hypotheses: str, skills: list[str]) -> str:
    """Run the validation registry against a future typed Research handoff.

    Phase 7 will route typed ``FrozenHypothesis`` requests through the explicit
    ``run_validation_pipeline`` helper.  Retain this string-based compatibility
    seam until that transport change lands.
    """
    config = build_validation_team_config()
    return await run_agent(config, f"## Research hypotheses\n{hypotheses}")


async def run_team(message: str, history: list[Message], skills: list[str]) -> str:
    """Backward-compatible runtime entrypoint for the active Analyst Team."""
    return await run_analyst_team(message, history, skills)
