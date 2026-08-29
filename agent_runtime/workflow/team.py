"""Research workflow team definitions (backend-agnostic).

The Analyst Team is the only stage currently invoked by the live runtime.
Research and Validation Team seams live here too, with empty registries ready
for their future subagents.  Teams are declared as neutral ``TeamSpec`` /
``SubagentSpec`` objects (see ``backends/base.py``); the concrete SDK that runs
them is chosen at runtime by ``AGENT_BACKEND`` via ``get_backend()``.
"""

from __future__ import annotations

from agent_runtime.models import Message
from agent_runtime.workflow.backends import (
    Capability,
    SubagentSpec,
    TeamSpec,
    get_backend,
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

# Add analyst subagents here. Their names automatically become the root
# orchestrator's allowed_subagents (derived by each backend from the TeamSpec).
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
        capabilities=frozenset(),  # deterministic tools only, no web
        custom_tools=(get_market_snapshot, calculate_market_metrics),
    ),
]

# Future team seams. Add SubagentSpec entries as those teams are implemented.
RESEARCH_SUBAGENTS: list[SubagentSpec] = []
VALIDATION_SUBAGENTS: list[SubagentSpec] = []

# Backwards-compatible name for callers that previously imported SUBAGENTS.
SUBAGENTS = ANALYST_SUBAGENTS

# Neutral team specs — the unit each backend runs.
ANALYST_TEAM = TeamSpec(ORCHESTRATOR_INSTRUCTIONS, ANALYST_SUBAGENTS)
RESEARCH_TEAM = TeamSpec(RESEARCH_ORCHESTRATOR_INSTRUCTIONS, RESEARCH_SUBAGENTS)
VALIDATION_TEAM = TeamSpec(VALIDATION_ORCHESTRATOR_INSTRUCTIONS, VALIDATION_SUBAGENTS)

__all__ = [
    "ANALYST_SUBAGENTS",
    "ANALYST_TEAM",
    "RESEARCH_TEAM",
    "VALIDATION_TEAM",
    "ORCHESTRATOR_INSTRUCTIONS",
    "Capability",
    "run_team",
    "run_analyst_team",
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


async def run_analyst_team(
    message: str, history: list[Message], skills: list[str]
) -> str:
    """Run the active Analyst Team on the selected backend."""
    prompt = _build_prompt(message, history, skills)
    return await get_backend().run(ANALYST_TEAM, prompt)


async def run_team(message: str, history: list[Message], skills: list[str]) -> str:
    """Backward-compatible runtime entrypoint for the active Analyst Team."""
    return await run_analyst_team(message, history, skills)
