"""Analyst sub-team: subagent registry and direct-run helpers."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Literal

from agent_runtime.models import Message, TraceEvent
from agent_runtime.workflow import evidence_client, trace_client
from agent_runtime.workflow.agents import (
    build_direct_agent_config,
    run_agent_with_response_model,
)
from agent_runtime.workflow.analyst.prompts import (
    FUNDAMENTAL_INSTRUCTIONS,
    MACRO_INSTRUCTIONS,
    MARKET_INSTRUCTIONS,
    NEWS_INSTRUCTIONS,
    SENTIMENT_INSTRUCTIONS,
)
from agent_runtime.workflow.analyst.schema import (
    AnalystReport,
    AnalystSelection,
    AnalystTeamBundle,
    EvidenceRecord,
)
from agent_runtime.workflow.analyst.utils.fundamental_tools import (
    get_balance_sheet,
    get_cash_flow,
    get_company_overview,
    get_derived_fundamentals,
    get_income_statement,
)
from agent_runtime.workflow.analyst.utils.macro_tools import (
    get_derived_macro_measures,
    get_economic_series,
    get_macro_releases,
    search_macro_series,
)
from agent_runtime.workflow.analyst.utils.market_tools import (
    calculate_market_metrics,
    get_market_snapshot,
)
from agent_runtime.workflow.analyst.utils.news_tools import (
    get_global_news,
    get_news,
    search_news,
)
from agent_runtime.workflow.analyst.utils.sentiment_tools import (
    get_reddit_posts,
    get_sentiment_metrics,
    get_stocktwits_messages,
)
from agent_runtime.workflow.backends import SubagentSpec
from agent_runtime.workflow.prompts import ANALYST_ORCHESTRATOR_INSTRUCTIONS

logger = logging.getLogger(__name__)

# Each analyst runs as its own direct agent with a typed AnalystReport
# response; capabilities are irrelevant here since every analyst uses
# deterministic custom tools rather than backend-provided web search.
ANALYST_SUBAGENTS = [
    SubagentSpec(
        name="news_analyst",
        description="Retrieves and synthesizes news and macro events for an asset.",
        instructions=NEWS_INSTRUCTIONS,
        capabilities=frozenset(),
        custom_tools=(get_news, get_global_news, search_news),
    ),
    SubagentSpec(
        name="sentiment_analyst",
        description="Assesses retail and social sentiment for an asset.",
        instructions=SENTIMENT_INSTRUCTIONS,
        capabilities=frozenset(),
        custom_tools=(get_stocktwits_messages, get_reddit_posts, get_sentiment_metrics),
    ),
    SubagentSpec(
        name="fundamental_analyst",
        description="Analyzes an asset's financials and valuation via Yahoo Finance.",
        instructions=FUNDAMENTAL_INSTRUCTIONS,
        capabilities=frozenset(),
        custom_tools=(
            get_company_overview,
            get_income_statement,
            get_balance_sheet,
            get_cash_flow,
            get_derived_fundamentals,
        ),
    ),
    SubagentSpec(
        name="market_analyst",
        description="Analyzes price, volume, volatility, and drawdowns for an asset.",
        instructions=MARKET_INSTRUCTIONS,
        capabilities=frozenset(),
        custom_tools=(get_market_snapshot, calculate_market_metrics),
    ),
    SubagentSpec(
        name="macro_analyst",
        description=(
            "Analyzes economic time series, macro releases, and derived macro "
            "measures via FRED."
        ),
        instructions=MACRO_INSTRUCTIONS,
        capabilities=frozenset(),
        custom_tools=(
            get_economic_series,
            search_macro_series,
            get_macro_releases,
            get_derived_macro_measures,
        ),
    ),
]

# Maps subagent name -> short analyst key (e.g. "news_analyst" -> "news").
ANALYST_KEYS: dict[str, str] = {
    spec.name: spec.name.removesuffix("_analyst") for spec in ANALYST_SUBAGENTS
}

_NO_DATA_MESSAGES: dict[str, str] = {
    "news": "No relevant news information was found for this request.",
    "sentiment": "No relevant sentiment information was found for this request.",
    "fundamental": "No relevant fundamental information was found for this request.",
    "market": "No relevant market information was found for this request.",
    "macro": "No relevant macroeconomic information was found for this request.",
}

_UNAVAILABLE_MESSAGES: dict[str, str] = {
    "news": "No usable news findings were produced for this request.",
    "sentiment": "No usable sentiment findings were produced for this request.",
    "fundamental": "No usable fundamental findings were produced for this request.",
    "market": "No usable market findings were produced for this request.",
    "macro": "No usable macro findings were produced for this request.",
}


def _recovered_report(analyst_key: str) -> AnalystReport:
    """Return a neutral empty report after a recoverable specialist exception."""
    message = _UNAVAILABLE_MESSAGES.get(
        analyst_key, "No usable findings were produced for this request."
    )
    return AnalystReport(analyst=analyst_key, limitations=[message])


def _normalize_empty_report(report: AnalystReport) -> AnalystReport:
    """Make a successful lookup with no findings a neutral no-data result."""
    if report.findings:
        return report
    message = _NO_DATA_MESSAGES.get(
        report.analyst, "No relevant information was found for this request."
    )
    return report.model_copy(update={"limitations": [message]})


async def _emit_analyst_stage(
    stage: str,
    *,
    status: Literal["started", "completed", "failed"],
    actor: str = "analyst_orchestrator",
) -> None:
    await trace_client.emit(
        TraceEvent(kind="workflow_stage", actor=actor, name=stage, text=status)
    )


def _build_prompt(message: str, history: list[Message], skills: list[str]) -> str:
    parts: list[str] = [
        f"## Current date\n{datetime.now(timezone.utc).date().isoformat()}"
    ]
    if history:
        convo = "\n".join(f"{m.role}: {m.content}" for m in history)
        parts.append(f"## Prior conversation\n{convo}")
    if skills:
        parts.append("## Available skills\n" + ", ".join(skills))
    parts.append(f"## Task\n{message}")
    return "\n\n".join(parts)


async def run_one_analyst(spec: SubagentSpec, prompt: str) -> dict[str, Any]:
    """Run one analyst as a direct structured-output agent and return its report dict."""
    analyst_key = ANALYST_KEYS[spec.name]
    config = build_direct_agent_config(
        spec.instructions,
        custom_tools=spec.custom_tools,
        response_model=AnalystReport,
    )
    await _emit_analyst_stage(spec.name, status="started", actor=spec.name)

    def _override_analyst_name(report: AnalystReport) -> AnalystReport:
        return report.model_copy(update={"analyst": analyst_key})

    try:
        with trace_client.actor_scope(spec.name):
            report = await run_agent_with_response_model(
                config, prompt, AnalystReport, response_validator=_override_analyst_name
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("analyst %s failed: %s", spec.name, exc)
        report = _recovered_report(analyst_key)
        await trace_client.emit(
            TraceEvent(
                kind="diagnostic",
                actor=spec.name,
                name=spec.name,
                text=trace_client.truncate(
                    f"Recovered analyst exception: {type(exc).__name__}: {exc}"
                ),
            )
        )
        await _emit_analyst_stage(spec.name, status="completed", actor=spec.name)
        return report.model_dump(mode="json")

    report = _normalize_empty_report(report)

    # Publish each completed analyst's evidence immediately rather than waiting
    # for the other parallel analysts to finish.
    for finding in report.findings:
        await evidence_client.emit(
            EvidenceRecord(evidence_id=finding.evidence_id, data=finding.data)
        )
    await _emit_analyst_stage(spec.name, status="completed", actor=spec.name)
    return report.model_dump(mode="json")


async def select_relevant_analysts(prompt: str) -> list[SubagentSpec]:
    """Pick the analysts this request needs; fall back to all on failure."""
    config = build_direct_agent_config(
        ANALYST_ORCHESTRATOR_INSTRUCTIONS,
        response_model=AnalystSelection,
    )
    try:
        decision = await run_agent_with_response_model(config, prompt, AnalystSelection)
    except Exception as exc:  # noqa: BLE001
        logger.warning("analyst selection failed, defaulting to all analysts: %s", exc)
        return list(ANALYST_SUBAGENTS)

    selected = [
        spec for spec in ANALYST_SUBAGENTS if spec.name in decision.selected_analysts
    ]
    if not selected:
        logger.warning(
            "analyst selection named no recognized analyst (%r); defaulting to all",
            decision.selected_analysts,
        )
        return list(ANALYST_SUBAGENTS)
    return selected


async def run_analyst_team(
    message: str,
    history: list[Message],
    skills: list[str],
) -> AnalystTeamBundle:
    """Select the relevant analysts, run them in parallel, and return the bundle."""
    prompt = _build_prompt(message, history, skills)

    await _emit_analyst_stage("analyst_selection", status="started")
    selected_specs = await select_relevant_analysts(prompt)
    logger.info("analyst selection chose: %s", [spec.name for spec in selected_specs])
    await _emit_analyst_stage("analyst_selection", status="completed")

    results = await asyncio.gather(
        *(run_one_analyst(spec, prompt) for spec in selected_specs)
    )
    reports = [AnalystReport.model_validate(r) for r in results]
    evidence = [
        EvidenceRecord(evidence_id=f.evidence_id, data=f.data)
        for report in reports
        for f in report.findings
    ]
    return AnalystTeamBundle(
        research_question=message,
        analyst_reports=reports,
        evidence=evidence,
    )
