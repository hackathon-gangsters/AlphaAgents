"""Immutable contracts at the Research-to-Validation boundary.

These models are deliberately independent of the old narrative Analyst
workflow.  They let a caller submit a fully typed, auditable research input
while subsequent implementation stages add discovery and campaign execution
around the same artifacts.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, timedelta
from enum import Enum
from typing import TYPE_CHECKING, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    field_validator,
    model_validator,
)

from agent_runtime.backtest.contracts import MarketDataRequest
from agent_runtime.backtest.models import ENGINE_VERSION, BacktestMetrics
from agent_runtime.workflow.validation.models import (
    CostVariantSpec,
    DelayVariantSpec,
    ExperimentFailure,
    FrozenHypothesis,
    MarketDataSnapshotMetadata,
    ParameterVariantSpec,
    PortfolioSpec,
    ScalarParameter,
    SubperiodSpec,
    strategy_code_digest,
)

if TYPE_CHECKING:
    from agent_runtime.workflow.validation.results import ValidationRunResult


_HASH_PATTERN = r"^[a-f0-9]{64}$"
_PARAMETER_SET_IDS = ("low", "base", "high")


class FrozenResearchModel(BaseModel):
    """Strict, immutable base for every persisted Research artifact."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _validate_nonblank(value: str, *, field_name: str) -> str:
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
    return value


def _validate_unique_nonblank(
    values: tuple[str, ...], *, field_name: str
) -> tuple[str, ...]:
    for value in values:
        _validate_nonblank(value, field_name=field_name)
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} values must be unique")
    return values


def _validate_parameter_mapping(
    parameters: dict[str, ScalarParameter], *, field_name: str
) -> dict[str, ScalarParameter]:
    if not parameters:
        raise ValueError(f"{field_name} must contain at least one parameter")
    for name in parameters:
        _validate_nonblank(name, field_name="parameter names")
    return parameters


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


class EvidenceFinding(FrozenResearchModel):
    """One concise analyst claim tied to a durable evidence identifier."""

    evidence_id: str = Field(min_length=1)
    claim: str = Field(min_length=1)

    @field_validator("evidence_id", "claim")
    @classmethod
    def strings_must_not_be_blank(cls, value: str, info) -> str:
        return _validate_nonblank(value, field_name=info.field_name)


class AnalystOutput(FrozenResearchModel):
    """The typed, unchanged output of one selected analyst."""

    analyst: str = Field(min_length=1)
    findings: tuple[EvidenceFinding, ...] = ()
    limitations: tuple[str, ...] = ()

    @field_validator("analyst")
    @classmethod
    def analyst_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="analyst")

    @field_validator("limitations")
    @classmethod
    def limitations_must_not_be_blank(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="limitations")


class ResearchEvidence(FrozenResearchModel):
    """Decision-relevant values behind an analyst finding, without provenance."""

    evidence_id: str = Field(min_length=1)
    observation_end_date: date
    data: dict[str, JsonValue]

    @field_validator("evidence_id")
    @classmethod
    def evidence_id_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="evidence_id")

    @field_validator("data")
    @classmethod
    def data_must_be_json_safe(
        cls, value: dict[str, JsonValue]
    ) -> dict[str, JsonValue]:
        try:
            _canonical_json(value)
        except (TypeError, ValueError) as error:
            raise ValueError("evidence data must be JSON-safe") from error
        return value


class ResearchTeamInput(FrozenResearchModel):
    """The self-contained direct handoff into the Research workflow."""

    research_question: str = Field(min_length=1)
    analyst_reports: tuple[AnalystOutput, ...] = ()
    evidence: tuple[ResearchEvidence, ...] = ()

    @field_validator("research_question")
    @classmethod
    def research_question_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="research_question")

    @model_validator(mode="after")
    def findings_must_resolve_the_complete_evidence_set(self) -> ResearchTeamInput:
        evidence_ids = [item.evidence_id for item in self.evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("evidence IDs must be unique")

        referenced_ids = [
            finding.evidence_id
            for report in self.analyst_reports
            for finding in report.findings
        ]
        known_ids = set(evidence_ids)
        missing = sorted(set(referenced_ids) - known_ids)
        if missing:
            raise ValueError(
                "finding references unknown evidence ID(s): " + ", ".join(missing)
            )
        unreferenced = sorted(known_ids - set(referenced_ids))
        if unreferenced:
            raise ValueError(
                "evidence must be referenced by an analyst finding: "
                + ", ".join(unreferenced)
            )
        return self


class CampaignWindows(FrozenResearchModel):
    """Non-overlapping, runtime-owned discovery and validation dates."""

    discovery_start_date: date
    discovery_end_date: date
    validation_start_date: date
    validation_end_date: date
    research_cutoff_date: date | None = None

    @model_validator(mode="after")
    def dates_must_be_complete_and_non_overlapping(self) -> CampaignWindows:
        if self.discovery_end_date < self.discovery_start_date:
            raise ValueError("discovery end_date cannot precede discovery start_date")
        if self.validation_end_date < self.validation_start_date:
            raise ValueError("validation end_date cannot precede validation start_date")
        if self.discovery_end_date >= self.validation_start_date:
            raise ValueError("discovery and validation windows cannot overlap")
        if (
            self.research_cutoff_date is not None
            and self.research_cutoff_date != self.discovery_end_date
        ):
            raise ValueError("research_cutoff_date must equal discovery_end_date")
        object.__setattr__(self, "research_cutoff_date", self.discovery_end_date)
        return self


class ResearchJobRequest(FrozenResearchModel):
    """Direct research input and the date from which its windows are derived."""

    research_input: ResearchTeamInput
    as_of_date: date = Field(default_factory=date.today)

    @model_validator(mode="after")
    def input_must_precede_its_derived_research_cutoff(self) -> ResearchJobRequest:
        # Keep the date calculation in the policy module so all callers use one
        # deterministic definition.  A local import avoids a module cycle.
        from agent_runtime.workflow.research.specification import (
            build_campaign_windows,
            validate_research_input,
        )

        validate_research_input(
            self.research_input, build_campaign_windows(self.as_of_date)
        )
        return self


class CandidateThesis(FrozenResearchModel):
    """One evidence-backed, falsifiable research claim."""

    thesis_id: str = Field(min_length=1)
    claim: str = Field(min_length=1)
    mechanism: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    supporting_evidence: tuple[str, ...] = Field(min_length=1)
    conflicting_evidence: tuple[str, ...] = ()
    falsification_criteria: tuple[str, ...] = Field(min_length=1)

    @field_validator("thesis_id", "claim", "mechanism", "rationale")
    @classmethod
    def material_strings_must_not_be_blank(cls, value: str, info) -> str:
        return _validate_nonblank(value, field_name=info.field_name)

    @field_validator(
        "supporting_evidence", "conflicting_evidence", "falsification_criteria"
    )
    @classmethod
    def references_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...], info
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name=info.field_name)

    @model_validator(mode="after")
    def support_and_conflict_references_must_not_overlap(self) -> CandidateThesis:
        overlap = set(self.supporting_evidence) & set(self.conflicting_evidence)
        if overlap:
            raise ValueError(
                "supporting_evidence and conflicting_evidence cannot overlap: "
                + ", ".join(sorted(overlap))
            )
        return self


class ThesisResearchResult(FrozenResearchModel):
    """The Thesis Researcher's complete or evidence-limited response."""

    status: Literal["COMPLETED", "INSUFFICIENT_EVIDENCE"]
    theses: tuple[CandidateThesis, ...] = ()
    limitations: tuple[str, ...] = ()

    @field_validator("limitations")
    @classmethod
    def limitations_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="limitations")

    @model_validator(mode="after")
    def status_must_match_thesis_cardinality(self) -> ThesisResearchResult:
        thesis_ids = [thesis.thesis_id for thesis in self.theses]
        if len(thesis_ids) != len(set(thesis_ids)):
            raise ValueError("thesis IDs must be unique")
        if self.status == "COMPLETED" and len(self.theses) != 2:
            raise ValueError("completed thesis research requires exactly two theses")
        if self.status == "INSUFFICIENT_EVIDENCE" and len(self.theses) >= 2:
            raise ValueError(
                "insufficient thesis research must contain fewer than two theses"
            )
        return self


class StrategyParameterSet(FrozenResearchModel):
    """One of the three fixed neighboring configurations in a strategy family."""

    parameter_set_id: Literal["low", "base", "high"]
    parameters: dict[str, ScalarParameter] = Field(min_length=1)
    rationale: str = Field(min_length=1)

    @field_validator("parameters")
    @classmethod
    def parameter_names_must_be_nonblank(
        cls, values: dict[str, ScalarParameter]
    ) -> dict[str, ScalarParameter]:
        return _validate_parameter_mapping(values, field_name="parameters")

    @field_validator("rationale")
    @classmethod
    def rationale_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="rationale")


class StrategyFamilySpec(FrozenResearchModel):
    """One fixed OHLCV mechanism with exactly low/base/high parameters.

    ``family_hash`` is ``None`` while an agent response awaits preflight.  The
    deterministic preflight stage uses ``freeze_strategy_family`` to populate
    it after code and dry-run checks have passed; it is never agent-authored.
    """

    family_id: str = Field(min_length=1)
    thesis_id: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    universe: tuple[str, ...] = Field(min_length=1)
    benchmark: str = Field(min_length=1)
    signal_description: str = Field(min_length=1)
    entry_rule: str = Field(min_length=1)
    exit_rule: str = Field(min_length=1)
    holding_period: str | None = None
    strategy_code: str = Field(min_length=1)
    warmup_trading_days: int = Field(ge=0)
    max_positions: int = Field(gt=0)
    parameter_sets: tuple[StrategyParameterSet, ...] = Field(min_length=3, max_length=3)
    limitations: tuple[str, ...] = ()
    family_hash: str | None = Field(default=None, pattern=_HASH_PATTERN)

    @field_validator(
        "family_id",
        "thesis_id",
        "rationale",
        "benchmark",
        "signal_description",
        "entry_rule",
        "exit_rule",
        "strategy_code",
    )
    @classmethod
    def material_strings_must_not_be_blank(cls, value: str, info) -> str:
        return _validate_nonblank(value, field_name=info.field_name)

    @field_validator("universe")
    @classmethod
    def universe_symbols_must_not_be_blank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        for value in values:
            _validate_nonblank(value, field_name="universe symbols")
        return values

    @field_validator("holding_period")
    @classmethod
    def holding_period_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None:
            return _validate_nonblank(value, field_name="holding_period")
        return value

    @field_validator("limitations")
    @classmethod
    def limitations_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="limitations")

    @model_validator(mode="after")
    def parameter_sets_must_form_one_neighborhood(self) -> StrategyFamilySpec:
        received_ids = tuple(item.parameter_set_id for item in self.parameter_sets)
        if received_ids != _PARAMETER_SET_IDS:
            raise ValueError("parameter sets must be ordered low, base, high")

        expected_names = set(self.parameter_sets[0].parameters)
        for parameter_set in self.parameter_sets[1:]:
            if set(parameter_set.parameters) != expected_names:
                raise ValueError(
                    "low, base, and high parameter sets must use identical "
                    "parameter names"
                )

        for left_index, left in enumerate(self.parameter_sets):
            for right in self.parameter_sets[left_index + 1 :]:
                if all(
                    left.parameters[name].value == right.parameters[name].value
                    for name in expected_names
                ):
                    raise ValueError(
                        "every pair of parameter sets must differ by at least "
                        "one scalar value"
                    )

        if self.family_hash is not None and self.family_hash != self.canonical_hash():
            raise ValueError("family_hash does not match the canonical family")
        return self

    def canonical_payload(self) -> dict:
        """Return fields that determine a preflight-approved family identity."""
        return self.model_dump(mode="json", exclude={"family_hash"})

    def canonical_json(self) -> str:
        return _canonical_json(self.canonical_payload())

    def canonical_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


class StrategyResearchResult(FrozenResearchModel):
    """The Strategy Researcher's one-family-per-thesis response."""

    families: tuple[StrategyFamilySpec, ...] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def families_must_be_distinct(self) -> StrategyResearchResult:
        family_ids = [family.family_id for family in self.families]
        thesis_ids = [family.thesis_id for family in self.families]
        if len(family_ids) != len(set(family_ids)):
            raise ValueError("strategy family IDs must be unique")
        if len(thesis_ids) != len(set(thesis_ids)):
            raise ValueError("a strategy result must contain one family per thesis")
        return self


class PreflightFamilyStatus(str, Enum):
    """Terminal deterministic status for one proposed strategy family."""

    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class PreflightOutcome(str, Enum):
    """Campaign-relevant result of the bounded pre-discovery repair policy."""

    COMPLETED = "COMPLETED"
    REPAIR_REQUIRED = "REPAIR_REQUIRED"
    INSUFFICIENT_RESEARCH_EVIDENCE = "INSUFFICIENT_RESEARCH_EVIDENCE"


class PreflightConfigurationReport(FrozenResearchModel):
    """Deterministic checks for one low, base, or high parameter bundle."""

    parameter_set_id: Literal["low", "base", "high"]
    errors: tuple[str, ...] = ()

    @field_validator("errors")
    @classmethod
    def errors_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="preflight errors")


class PreflightFamilyReport(FrozenResearchModel):
    """The aggregated static and dry-run result for one strategy family.

    ``frozen_family`` is populated only for accepted families.  That makes the
    preflight boundary explicit: discovery can only receive a family whose
    runtime-owned hash was calculated after every configuration passed.
    """

    family_id: str = Field(min_length=1)
    status: PreflightFamilyStatus
    family_errors: tuple[str, ...] = ()
    configurations: tuple[PreflightConfigurationReport, ...] = Field(
        min_length=3, max_length=3
    )
    frozen_family: StrategyFamilySpec | None = None

    @field_validator("family_id")
    @classmethod
    def family_id_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="family_id")

    @field_validator("family_errors")
    @classmethod
    def family_errors_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="preflight errors")

    @model_validator(mode="after")
    def state_must_match_configuration_results(self) -> PreflightFamilyReport:
        parameter_set_ids = tuple(item.parameter_set_id for item in self.configurations)
        if parameter_set_ids != _PARAMETER_SET_IDS:
            raise ValueError("preflight configurations must be ordered low, base, high")

        has_errors = bool(self.family_errors) or any(
            item.errors for item in self.configurations
        )
        if self.status is PreflightFamilyStatus.ACCEPTED:
            if has_errors:
                raise ValueError("accepted preflight families cannot contain errors")
            if self.frozen_family is None:
                raise ValueError("accepted preflight families require frozen_family")
            if self.frozen_family.family_id != self.family_id:
                raise ValueError("frozen_family must match the preflight family_id")
            if self.frozen_family.family_hash is None:
                raise ValueError("accepted preflight families require a family_hash")
        elif self.frozen_family is not None:
            raise ValueError("rejected preflight families cannot include frozen_family")
        elif not has_errors:
            raise ValueError("rejected preflight families require at least one error")
        return self


class StrategyPreflightReport(FrozenResearchModel):
    """Complete deterministic preflight outcome before discovery may begin."""

    families: tuple[PreflightFamilyReport, ...] = Field(min_length=1, max_length=2)
    outcome: PreflightOutcome
    repair_attempted: bool = False
    initial_repair_errors: tuple[str, ...] = ()

    @field_validator("initial_repair_errors")
    @classmethod
    def initial_repair_errors_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="initial repair errors")

    @model_validator(mode="after")
    def family_ids_must_be_unique_and_repair_state_consistent(
        self,
    ) -> StrategyPreflightReport:
        family_ids = [family.family_id for family in self.families]
        if len(family_ids) != len(set(family_ids)):
            raise ValueError("preflight family IDs must be unique")
        if self.repair_attempted != bool(self.initial_repair_errors):
            raise ValueError(
                "initial_repair_errors are required exactly when repair_attempted"
            )
        has_rejected_family = any(
            family.status is PreflightFamilyStatus.REJECTED for family in self.families
        )
        has_accepted_family = any(
            family.status is PreflightFamilyStatus.ACCEPTED for family in self.families
        )
        expected_outcome = (
            PreflightOutcome.COMPLETED
            if not has_rejected_family
            else (
                PreflightOutcome.COMPLETED
                if self.repair_attempted and has_accepted_family
                else (
                    PreflightOutcome.INSUFFICIENT_RESEARCH_EVIDENCE
                    if self.repair_attempted
                    else PreflightOutcome.REPAIR_REQUIRED
                )
            )
        )
        if self.outcome is not expected_outcome:
            raise ValueError(
                "preflight outcome must match surviving families and repair state"
            )
        return self

    @property
    def accepted_families(self) -> tuple[StrategyFamilySpec, ...]:
        """Return only immutable, hash-frozen families eligible for discovery."""
        return tuple(
            family.frozen_family
            for family in self.families
            if family.status is PreflightFamilyStatus.ACCEPTED
            and family.frozen_family is not None
        )

    @property
    def rejected_family_ids(self) -> tuple[str, ...]:
        """Return stable identities for candidates that cannot progress."""
        return tuple(
            family.family_id
            for family in self.families
            if family.status is PreflightFamilyStatus.REJECTED
        )


class DiscoveryCandidateSpec(FrozenResearchModel):
    """The frozen executable identity for one discovery configuration."""

    candidate_id: str = Field(min_length=1)
    family_id: str = Field(min_length=1)
    family_hash: str = Field(pattern=_HASH_PATTERN)
    thesis_id: str = Field(min_length=1)
    parameter_set_id: Literal["low", "base", "high"]
    universe: tuple[str, ...] = Field(min_length=1)
    benchmark: str = Field(min_length=1)
    parameters: dict[str, ScalarParameter] = Field(min_length=1)
    strategy_code: str = Field(min_length=1)
    strategy_code_hash: str | None = Field(default=None, pattern=_HASH_PATTERN)
    warmup_trading_days: int = Field(ge=0)
    max_positions: int = Field(gt=0)

    @field_validator(
        "candidate_id", "family_id", "thesis_id", "benchmark", "strategy_code"
    )
    @classmethod
    def material_strings_must_not_be_blank(cls, value: str, info) -> str:
        return _validate_nonblank(value, field_name=info.field_name)

    @field_validator("universe")
    @classmethod
    def universe_symbols_must_be_nonblank_and_unique(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="universe symbols")

    @field_validator("parameters")
    @classmethod
    def parameter_names_must_be_nonblank(
        cls, values: dict[str, ScalarParameter]
    ) -> dict[str, ScalarParameter]:
        return _validate_parameter_mapping(values, field_name="parameters")

    @model_validator(mode="after")
    def executable_identity_must_be_consistent(self) -> DiscoveryCandidateSpec:
        if self.max_positions > len(self.universe):
            raise ValueError("max_positions cannot exceed universe size")
        digest = strategy_code_digest(self.strategy_code)
        if self.strategy_code_hash is not None and self.strategy_code_hash != digest:
            raise ValueError("strategy_code_hash does not match strategy_code")
        object.__setattr__(self, "strategy_code_hash", digest)
        return self


class DiscoveryExperimentSpec(FrozenResearchModel):
    """The complete frozen discovery experiment and its canonical hash."""

    campaign_id: str = Field(min_length=1)
    market_data: MarketDataRequest
    subperiods: tuple[SubperiodSpec, ...] = Field(min_length=4, max_length=4)
    candidates: tuple[DiscoveryCandidateSpec, ...] = Field(min_length=1, max_length=6)
    portfolio: PortfolioSpec
    cost_stress: CostVariantSpec
    delay_stress: DelayVariantSpec
    engine_version: str = Field(default=ENGINE_VERSION, min_length=1)
    spec_hash: str | None = Field(default=None, pattern=_HASH_PATTERN)

    @field_validator("campaign_id", "engine_version")
    @classmethod
    def strings_must_not_be_blank(cls, value: str, info) -> str:
        return _validate_nonblank(value, field_name=info.field_name)

    @model_validator(mode="after")
    def spec_must_be_complete_and_canonical(self) -> DiscoveryExperimentSpec:
        candidate_ids = [candidate.candidate_id for candidate in self.candidates]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError("discovery candidate IDs must be unique")
        candidate_keys = [
            (candidate.family_id, candidate.parameter_set_id)
            for candidate in self.candidates
        ]
        if len(candidate_keys) != len(set(candidate_keys)):
            raise ValueError(
                "a discovery specification cannot repeat a family parameter set"
            )
        if any(
            candidate.max_positions > self.portfolio.max_positions
            for candidate in self.candidates
        ):
            raise ValueError(
                "portfolio max_positions must support every discovery candidate"
            )
        if any(
            candidate.warmup_trading_days > self.market_data.warmup_trading_days
            for candidate in self.candidates
        ):
            raise ValueError("market-data warmup must cover every discovery candidate")
        if self.cost_stress.transaction_cost_bps <= self.portfolio.transaction_cost_bps:
            raise ValueError("cost stress must exceed the baseline transaction cost")

        previous_end: date | None = None
        for subperiod in self.subperiods:
            if (
                subperiod.start_date < self.market_data.test_start_date
                or subperiod.end_date > self.market_data.test_end_date
            ):
                raise ValueError("discovery subperiod must be contained in the window")
            if (
                previous_end is not None
                and subperiod.start_date != previous_end + timedelta(days=1)
            ):
                raise ValueError("discovery subperiods must be consecutive")
            previous_end = subperiod.end_date

        if self.subperiods[0].start_date != self.market_data.test_start_date:
            raise ValueError("discovery subperiods must begin at discovery start")
        if self.subperiods[-1].end_date != self.market_data.test_end_date:
            raise ValueError("discovery subperiods must end at discovery end")

        expected_hash = self.canonical_hash()
        if self.spec_hash is not None and self.spec_hash != expected_hash:
            raise ValueError("spec_hash does not match the canonical specification")
        object.__setattr__(self, "spec_hash", expected_hash)
        return self

    def canonical_payload(self) -> dict:
        return self.model_dump(mode="json", exclude={"spec_hash"})

    def canonical_json(self) -> str:
        return _canonical_json(self.canonical_payload())

    def canonical_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


class DiscoveryRunSummary(FrozenResearchModel):
    """Compact persisted outcome for one completed discovery engine run."""

    run_id: str = Field(min_length=1)
    metrics: BacktestMetrics
    warnings: tuple[str, ...] = ()

    @field_validator("run_id")
    @classmethod
    def run_id_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="run_id")

    @field_validator("warnings")
    @classmethod
    def warnings_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="warnings")


class DiscoveryCandidateStatus(str, Enum):
    """Whether all planned discovery runs for a candidate completed."""

    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class DiscoveryCandidateResult(FrozenResearchModel):
    """One candidate's compact discovery runs or its independent failure."""

    candidate_id: str = Field(min_length=1)
    status: DiscoveryCandidateStatus
    baseline: DiscoveryRunSummary | None = None
    cost_stress: DiscoveryRunSummary | None = None
    delay_stress: DiscoveryRunSummary | None = None
    subperiods: tuple[DiscoveryRunSummary, ...] = ()
    warnings: tuple[str, ...] = ()
    eligibility_failures: tuple[str, ...] = ()
    failure: ExperimentFailure | None = None

    @field_validator("candidate_id")
    @classmethod
    def candidate_id_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="candidate_id")

    @field_validator("warnings", "eligibility_failures")
    @classmethod
    def messages_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...], info
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name=info.field_name)

    @model_validator(mode="after")
    def result_state_must_match_status(self) -> DiscoveryCandidateResult:
        if self.status is DiscoveryCandidateStatus.COMPLETED:
            if (
                self.baseline is None
                or self.cost_stress is None
                or self.delay_stress is None
                or self.failure is not None
            ):
                raise ValueError(
                    "completed discovery candidates require baseline and stress "
                    "summaries without a failure"
                )
        elif self.failure is None:
            raise ValueError("failed discovery candidates require a failure")
        return self


class SelectionDiagnostics(FrozenResearchModel):
    """Deterministic compact facts a Strategy Selector may cite."""

    candidate_id: str = Field(min_length=1)
    eligible: bool
    positive_subperiod_count: int = Field(ge=0, le=4)
    worst_subperiod_sharpe_ratio: float
    subperiod_sharpe_range: float = Field(ge=0)
    strongest_subperiod_profit_share_pct: float = Field(ge=0)
    cost_stress_total_return_pct: float
    cost_stress_degradation_pct: float
    delay_stress_degradation_pct: float
    maximum_drawdown_pct: float = Field(le=0)
    baseline_trade_count: int = Field(ge=0)
    family_configuration_agreement: float = Field(ge=0, le=1)
    evidence_paths: tuple[str, ...] = Field(min_length=1)

    @field_validator("candidate_id")
    @classmethod
    def candidate_id_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="candidate_id")

    @field_validator("evidence_paths")
    @classmethod
    def evidence_paths_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="evidence_paths")

    @field_validator(
        "worst_subperiod_sharpe_ratio",
        "subperiod_sharpe_range",
        "strongest_subperiod_profit_share_pct",
        "cost_stress_total_return_pct",
        "cost_stress_degradation_pct",
        "delay_stress_degradation_pct",
        "maximum_drawdown_pct",
        "family_configuration_agreement",
    )
    @classmethod
    def numeric_diagnostics_must_be_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("selection diagnostics must be finite")
        return value


class DiscoveryResult(FrozenResearchModel):
    """The compact persisted discovery payload; raw backtest series stay local."""

    specification: DiscoveryExperimentSpec
    snapshot: MarketDataSnapshotMetadata | None = None
    benchmark: tuple[DiscoveryRunSummary, ...] = ()
    candidates: tuple[DiscoveryCandidateResult, ...] = ()
    diagnostics: tuple[SelectionDiagnostics, ...] = ()
    failure: ExperimentFailure | None = None

    @model_validator(mode="after")
    def result_must_reference_its_frozen_specification(self) -> DiscoveryResult:
        specification_ids = {
            item.candidate_id for item in self.specification.candidates
        }
        candidate_ids = [item.candidate_id for item in self.candidates]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError("discovery candidate results must be unique")
        unknown_candidates = set(candidate_ids) - specification_ids
        if unknown_candidates:
            raise ValueError(
                "discovery result has unknown candidate ID(s): "
                + ", ".join(sorted(unknown_candidates))
            )
        diagnostic_ids = [item.candidate_id for item in self.diagnostics]
        if len(diagnostic_ids) != len(set(diagnostic_ids)):
            raise ValueError("selection diagnostics must be unique per candidate")
        unknown_diagnostics = set(diagnostic_ids) - specification_ids
        if unknown_diagnostics:
            raise ValueError(
                "selection diagnostics have unknown candidate ID(s): "
                + ", ".join(sorted(unknown_diagnostics))
            )
        return self


class SelectionReason(FrozenResearchModel):
    """One selector rationale backed by registered discovery evidence paths."""

    text: str = Field(min_length=1)
    evidence_refs: tuple[str, ...] = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="text")

    @field_validator("evidence_refs")
    @classmethod
    def evidence_refs_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="evidence_refs")


class SelectedStrategy(FrozenResearchModel):
    """One ordered candidate chosen as its family's validation baseline."""

    candidate_id: str = Field(min_length=1)
    family_id: str = Field(min_length=1)
    discovery_rank: int = Field(ge=1)
    reasons: tuple[SelectionReason, ...] = Field(min_length=1)

    @field_validator("candidate_id", "family_id")
    @classmethod
    def identifiers_must_not_be_blank(cls, value: str, info) -> str:
        return _validate_nonblank(value, field_name=info.field_name)


class StrategySelection(FrozenResearchModel):
    """The selector's ordered, evidence-cited choices (at most one per family)."""

    selections: tuple[SelectedStrategy, ...] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def selections_must_have_unique_families_and_ranks(self) -> StrategySelection:
        candidate_ids = [item.candidate_id for item in self.selections]
        family_ids = [item.family_id for item in self.selections]
        ranks = [item.discovery_rank for item in self.selections]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError("selected candidate IDs must be unique")
        if len(family_ids) != len(set(family_ids)):
            raise ValueError("a selector may choose at most one candidate per family")
        if tuple(ranks) != tuple(range(1, len(ranks) + 1)):
            raise ValueError("discovery ranks must be consecutive starting at one")
        return self


class StrategySelectorCandidateContext(FrozenResearchModel):
    """The compact, non-executable view of one discovery candidate.

    This is the complete per-candidate surface supplied to the Strategy
    Selector. It intentionally excludes strategy source, parameters, market
    bars, equity curves, positions, and trades. The selector can therefore
    interpret deterministic diagnostics, but cannot alter or rerun a trial.
    """

    candidate_id: str = Field(min_length=1)
    family_id: str = Field(min_length=1)
    thesis_id: str = Field(min_length=1)
    parameter_set_id: Literal["low", "base", "high"]
    eligible: bool
    warnings: tuple[str, ...] = ()
    eligibility_failures: tuple[str, ...] = ()
    diagnostics: SelectionDiagnostics

    @field_validator("candidate_id", "family_id", "thesis_id")
    @classmethod
    def identifiers_must_not_be_blank(cls, value: str, info) -> str:
        return _validate_nonblank(value, field_name=info.field_name)

    @field_validator("warnings", "eligibility_failures")
    @classmethod
    def messages_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...], info
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name=info.field_name)

    @model_validator(mode="after")
    def diagnostic_identity_and_eligibility_must_match(
        self,
    ) -> StrategySelectorCandidateContext:
        if self.diagnostics.candidate_id != self.candidate_id:
            raise ValueError("selector diagnostics must match candidate_id")
        if self.diagnostics.eligible != self.eligible:
            raise ValueError("selector eligibility must match diagnostics")
        return self


class StrategySelectorContext(FrozenResearchModel):
    """All compact, citable discovery facts supplied to the Selector."""

    campaign_id: str = Field(min_length=1)
    discovery_spec_hash: str = Field(pattern=_HASH_PATTERN)
    candidates: tuple[StrategySelectorCandidateContext, ...] = Field(
        min_length=1, max_length=6
    )

    @field_validator("campaign_id")
    @classmethod
    def campaign_id_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="campaign_id")

    @model_validator(mode="after")
    def candidates_must_be_unique(self) -> StrategySelectorContext:
        candidate_ids = [candidate.candidate_id for candidate in self.candidates]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError("selector context candidate IDs must be unique")
        return self


class DiscoveryLineage(FrozenResearchModel):
    """Hashes and IDs needed to reproduce a frozen validation handoff."""

    campaign_id: str = Field(min_length=1)
    discovery_spec_hash: str = Field(pattern=_HASH_PATTERN)
    family_id: str = Field(min_length=1)
    family_hash: str = Field(pattern=_HASH_PATTERN)
    selected_candidate_id: str = Field(min_length=1)

    @field_validator("campaign_id", "family_id", "selected_candidate_id")
    @classmethod
    def identifiers_must_not_be_blank(cls, value: str, info) -> str:
        return _validate_nonblank(value, field_name=info.field_name)


class ValidationCandidate(FrozenResearchModel):
    """An immutable discovery baseline plus preregistered family variants."""

    hypothesis: FrozenHypothesis
    parameter_variants: tuple[ParameterVariantSpec, ...] = ()
    discovery_lineage: DiscoveryLineage

    @model_validator(mode="after")
    def variants_must_match_the_frozen_baseline(self) -> ValidationCandidate:
        variant_ids = [variant.variant_id for variant in self.parameter_variants]
        if len(variant_ids) != len(set(variant_ids)):
            raise ValueError("parameter variant IDs must be unique")
        baseline_names = set(self.hypothesis.parameters)
        for variant in self.parameter_variants:
            if set(variant.parameters) != baseline_names:
                raise ValueError(
                    "parameter variants must use exactly the baseline parameter names"
                )
            if all(
                variant.parameters[name].value == self.hypothesis.parameters[name].value
                for name in baseline_names
            ):
                raise ValueError("parameter variant must change a baseline parameter")
        return self


class CampaignOutcome(str, Enum):
    """The single terminal campaign state, including all no-result boundaries."""

    SUPPORTED = "SUPPORTED"
    MIXED_FALLBACK = "MIXED_FALLBACK"
    INSUFFICIENT_RESEARCH_EVIDENCE = "INSUFFICIENT_RESEARCH_EVIDENCE"
    DISCOVERY_INSUFFICIENT_EVIDENCE = "DISCOVERY_INSUFFICIENT_EVIDENCE"
    NO_ELIGIBLE_FINALISTS = "NO_ELIGIBLE_FINALISTS"
    NO_VALIDATED_STRATEGY = "NO_VALIDATED_STRATEGY"


class FinalistValidationResult(FrozenResearchModel):
    """One complete Validation Team result tied to discovery order."""

    hypothesis_id: str = Field(min_length=1)
    discovery_rank: int = Field(ge=1)
    result: ValidationRunResult

    @field_validator("hypothesis_id")
    @classmethod
    def hypothesis_id_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="hypothesis_id")


class ResearchCampaignResult(FrozenResearchModel):
    """Self-contained final payload of the complete Research campaign."""

    outcome: CampaignOutcome
    campaign_id: str = Field(min_length=1)
    windows: CampaignWindows
    theses: tuple[CandidateThesis, ...] = ()
    strategy_families: tuple[StrategyFamilySpec, ...] = ()
    discovery: DiscoveryResult | None = None
    selection: StrategySelection | None = None
    finalists: tuple[ValidationCandidate, ...] = Field(max_length=2, default=())
    validations: tuple[FinalistValidationResult, ...] = Field(max_length=2, default=())
    selected_hypothesis_id: str | None = None
    limitations: tuple[str, ...] = ()

    @field_validator("campaign_id")
    @classmethod
    def campaign_id_must_not_be_blank(cls, value: str) -> str:
        return _validate_nonblank(value, field_name="campaign_id")

    @field_validator("selected_hypothesis_id")
    @classmethod
    def selected_hypothesis_id_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None:
            return _validate_nonblank(value, field_name="selected_hypothesis_id")
        return value

    @field_validator("limitations")
    @classmethod
    def limitations_must_be_unique_and_nonblank(
        cls, values: tuple[str, ...]
    ) -> tuple[str, ...]:
        return _validate_unique_nonblank(values, field_name="limitations")

    @model_validator(mode="after")
    def campaign_references_must_be_consistent(self) -> ResearchCampaignResult:
        finalist_ids = [
            finalist.hypothesis.hypothesis_id for finalist in self.finalists
        ]
        if len(finalist_ids) != len(set(finalist_ids)):
            raise ValueError("finalist hypothesis IDs must be unique")
        validation_ids = [validation.hypothesis_id for validation in self.validations]
        if len(validation_ids) != len(set(validation_ids)):
            raise ValueError("validation hypothesis IDs must be unique")
        if set(validation_ids) - set(finalist_ids):
            raise ValueError("every validation result must belong to a finalist")
        validation_ranks = [
            validation.discovery_rank for validation in self.validations
        ]
        if len(validation_ranks) != len(set(validation_ranks)):
            raise ValueError("validation discovery ranks must be unique")

        finalists_by_id = {
            finalist.hypothesis.hypothesis_id: finalist for finalist in self.finalists
        }
        validations_by_id = {
            validation.hypothesis_id: validation for validation in self.validations
        }
        for hypothesis_id, validation in validations_by_id.items():
            if validation.result.experiment.hypothesis_id != hypothesis_id:
                raise ValueError(
                    "validation result hypothesis_id must match its finalist"
                )

        if self.selection is None:
            if self.finalists or self.validations:
                raise ValueError(
                    "finalists and validations require a strategy selection"
                )
        else:
            selected_ids = tuple(
                item.candidate_id for item in self.selection.selections
            )
            if tuple(finalist_ids) != selected_ids:
                raise ValueError(
                    "finalists must exactly match the ordered strategy selection"
                )
            if tuple(validation_ids) != selected_ids:
                raise ValueError(
                    "every ordered finalist requires one validation result"
                )
            expected_ranks = tuple(
                item.discovery_rank for item in self.selection.selections
            )
            if tuple(validation_ranks) != expected_ranks:
                raise ValueError(
                    "validation ranks must preserve the strategy selection order"
                )

            for hypothesis_id, finalist in finalists_by_id.items():
                if (
                    finalist.discovery_lineage.selected_candidate_id != hypothesis_id
                    or finalist.discovery_lineage.campaign_id != self.campaign_id
                ):
                    raise ValueError(
                        "finalist lineage must match its campaign and baseline"
                    )

        selected_outcomes = {
            CampaignOutcome.SUPPORTED,
            CampaignOutcome.MIXED_FALLBACK,
        }
        if self.outcome in selected_outcomes:
            if self.selected_hypothesis_id is None:
                raise ValueError(
                    "selected campaign outcomes require selected_hypothesis_id"
                )
            if self.selected_hypothesis_id not in finalist_ids:
                raise ValueError("selected_hypothesis_id must identify a finalist")
            selected_validation = validations_by_id.get(self.selected_hypothesis_id)
            if selected_validation is None:
                raise ValueError("selected hypothesis requires a validation result")
            expected_verdict = (
                "SUPPORTED" if self.outcome is CampaignOutcome.SUPPORTED else "MIXED"
            )
            if selected_validation.result.verdict.outcome != expected_verdict:
                raise ValueError(
                    "selected campaign outcome must match its validation verdict"
                )
            ordered_validations = tuple(
                sorted(self.validations, key=lambda item: item.discovery_rank)
            )
            if self.outcome is CampaignOutcome.MIXED_FALLBACK and any(
                item.result.verdict.outcome == "SUPPORTED"
                for item in ordered_validations
            ):
                raise ValueError(
                    "mixed fallback is invalid when a finalist is supported"
                )
            same_outcome = [
                item
                for item in ordered_validations
                if item.result.verdict.outcome == expected_verdict
            ]
            if (
                same_outcome
                and self.selected_hypothesis_id != same_outcome[0].hypothesis_id
            ):
                raise ValueError(
                    "selected hypothesis must be the highest discovery-ranked verdict"
                )
        elif self.selected_hypothesis_id is not None:
            raise ValueError("no-result campaign outcomes cannot select a hypothesis")
        elif self.outcome is CampaignOutcome.NO_VALIDATED_STRATEGY:
            if not self.validations:
                raise ValueError("no validated strategy requires finalist validations")
            if any(
                validation.result.verdict.outcome in {"SUPPORTED", "MIXED"}
                for validation in self.validations
            ):
                raise ValueError(
                    "no validated strategy is invalid when a finalist is supported or mixed"
                )
        return self


# Resolve the only forward import after ValidationRunResult has imported its
# validation dependencies.  This keeps research models importable on their own.
from agent_runtime.workflow.validation.results import ValidationRunResult  # noqa: E402

FinalistValidationResult.model_rebuild()
