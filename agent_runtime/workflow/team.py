"""Trading-analyst agent team.

Declares the orchestrator + subagent registry for the trading team; the SDK
plumbing lives in ``agents.py``.  To add an analyst, append one ``SubagentSpec``
to ``SUBAGENTS`` — its name flows into ``allowed_subagents`` automatically.
"""

from __future__ import annotations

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
)
from agent_runtime.workflow.trace_client import TRACE_HOOKS

# Subagent registry — add a SubagentSpec here to add an analyst.
SUBAGENTS = [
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


async def run_team(message: str, history: list[Message], skills: list[str]) -> str:
    """Run the analyst team and return the orchestrator's final answer."""
    config = build_team_config(ORCHESTRATOR_INSTRUCTIONS, SUBAGENTS, hooks=TRACE_HOOKS)
    return await run_agent(config, _build_prompt(message, history, skills))
