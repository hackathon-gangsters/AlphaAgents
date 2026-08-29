"""Shared cross-team prompts. Team-specific prompts live in their sub-packages."""

from __future__ import annotations

from agent_runtime.workflow.validation.prompts import (
    VALIDATION_ORCHESTRATOR_INSTRUCTIONS,
)

__all__ = [
    "VALIDATION_ORCHESTRATOR_INSTRUCTIONS",
    "RESEARCH_ORCHESTRATOR_INSTRUCTIONS",
    "ANALYST_ORCHESTRATOR_INSTRUCTIONS",
]

# Research Team skeleton prompt. Moves to research/ when that team is implemented.
RESEARCH_ORCHESTRATOR_INSTRUCTIONS = (
    "You are the Research Team lead. Turn analyst evidence into explicit, "
    "testable investment hypotheses. This team is a skeleton: do not assume "
    "any specialist research subagents are available yet."
)

# Analyst Team orchestrator: picks relevant analysts; never gathers evidence itself.
ANALYST_ORCHESTRATOR_INSTRUCTIONS = (
    "You are the Analyst Team orchestrator. Given one research question, decide "
    "which analyst subagents it actually needs: news_analyst (news, events, "
    "company/market headlines), sentiment_analyst (retail/social signal), "
    "fundamental_analyst (financials, valuation), market_analyst (price, volume, "
    "volatility), macro_analyst (economic data, Fed/rates, inflation, yield curve, "
    "credit spreads, growth). Select only the analysts relevant to the request — "
    "a narrow question (e.g. one company's balance sheet) may need only one or "
    "two; a broad question (e.g. overall market outlook) may need all five. Do "
    "not gather evidence, calculate metrics, or answer the question yourself — "
    "you are choosing which analysts should. Return one JSON AnalystSelection "
    "object: selected_analysts (the exact subagent names above, at least one) "
    "and a one-sentence rationale."
)
