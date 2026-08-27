"""Runtime-owned date and hash policy for Research discovery campaigns."""

from __future__ import annotations

from datetime import date

from agent_runtime.workflow.research.models import (
    CampaignWindows,
    ResearchTeamInput,
    StrategyFamilySpec,
)
from agent_runtime.workflow.validation.models import SubperiodSpec

_VALIDATION_YEARS = 4
_DISCOVERY_YEARS = 8
_DISCOVERY_SUBPERIOD_YEARS = 2


def build_campaign_windows(as_of_date: date) -> CampaignWindows:
    """Derive the complete historical windows from one persisted job date.

    Validation always uses the four calendar years ending in the year before
    ``as_of_date``.  Discovery therefore uses the eight complete calendar
    years immediately before validation.  This policy never inspects the day
    or month, which prevents a partial current year entering either window.
    """
    if as_of_date > date.today():
        raise ValueError("as_of_date cannot be in the future")

    validation_end_year = as_of_date.year - 1
    validation_start_year = validation_end_year - _VALIDATION_YEARS + 1
    discovery_end_year = validation_start_year - 1
    discovery_start_year = discovery_end_year - _DISCOVERY_YEARS + 1

    return CampaignWindows(
        discovery_start_date=date(discovery_start_year, 1, 1),
        discovery_end_date=date(discovery_end_year, 12, 31),
        validation_start_date=date(validation_start_year, 1, 1),
        validation_end_date=date(validation_end_year, 12, 31),
    )


def build_discovery_subperiods(windows: CampaignWindows) -> tuple[SubperiodSpec, ...]:
    """Return the four fixed consecutive two-year discovery subperiods."""
    expected_end_year = windows.discovery_start_date.year + _DISCOVERY_YEARS - 1
    if (
        windows.discovery_start_date != date(windows.discovery_start_date.year, 1, 1)
        or windows.discovery_end_date != date(expected_end_year, 12, 31)
    ):
        raise ValueError(
            "discovery windows must contain exactly eight complete calendar years"
        )

    subperiods: list[SubperiodSpec] = []
    for offset in range(0, _DISCOVERY_YEARS, _DISCOVERY_SUBPERIOD_YEARS):
        start_year = windows.discovery_start_date.year + offset
        end_year = start_year + _DISCOVERY_SUBPERIOD_YEARS - 1
        subperiods.append(
            SubperiodSpec(
                subperiod_id=f"{start_year}_{end_year}",
                start_date=date(start_year, 1, 1),
                end_date=date(end_year, 12, 31),
                rationale=(
                    "Fixed consecutive two-year subperiod in the standard "
                    "eight-year discovery window."
                ),
            )
        )
    return tuple(subperiods)


def validate_research_input(
    research_input: ResearchTeamInput, windows: CampaignWindows
) -> ResearchTeamInput:
    """Ensure every input observation was available by the research cutoff."""
    late_evidence = [
        evidence.evidence_id
        for evidence in research_input.evidence
        if evidence.observation_end_date > windows.research_cutoff_date
    ]
    if late_evidence:
        raise ValueError(
            "evidence observation_end_date exceeds research cutoff "
            f"{windows.research_cutoff_date.isoformat()}: "
            + ", ".join(sorted(late_evidence))
        )
    return research_input


def freeze_strategy_family(family: StrategyFamilySpec) -> StrategyFamilySpec:
    """Attach the deterministic family identity after successful preflight.

    The preflight implementation in the next stage owns when this helper is
    called.  Using a model copy preserves immutability and makes the before /
    after boundary explicit in traces and persisted artifacts.
    """
    return family.model_copy(update={"family_hash": family.canonical_hash()})
