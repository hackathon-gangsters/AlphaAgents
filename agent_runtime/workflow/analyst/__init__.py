"""Lazy public surface for the analyst sub-team package."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "EvidenceFinding": ("schema", "EvidenceFinding"),
    "AnalystReport": ("schema", "AnalystReport"),
    "EvidenceRecord": ("schema", "EvidenceRecord"),
    "AnalystTeamBundle": ("schema", "AnalystTeamBundle"),
    "AnalystSelection": ("schema", "AnalystSelection"),
    "NEWS_INSTRUCTIONS": ("prompts", "NEWS_INSTRUCTIONS"),
    "SENTIMENT_INSTRUCTIONS": ("prompts", "SENTIMENT_INSTRUCTIONS"),
    "FUNDAMENTAL_INSTRUCTIONS": ("prompts", "FUNDAMENTAL_INSTRUCTIONS"),
    "MARKET_INSTRUCTIONS": ("prompts", "MARKET_INSTRUCTIONS"),
    "MACRO_INSTRUCTIONS": ("prompts", "MACRO_INSTRUCTIONS"),
    "ANALYST_SUBAGENTS": ("team", "ANALYST_SUBAGENTS"),
    "ANALYST_KEYS": ("team", "ANALYST_KEYS"),
    "run_analyst_team": ("team", "run_analyst_team"),
    "run_one_analyst": ("team", "run_one_analyst"),
    "select_relevant_analysts": ("team", "select_relevant_analysts"),
}


def __getattr__(name: str) -> Any:
    try:
        module_name, attribute_name = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
    value = getattr(import_module(f"{__name__}.{module_name}"), attribute_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted((*globals(), *_EXPORTS))


__all__ = list(_EXPORTS)
