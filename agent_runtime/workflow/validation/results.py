"""Self-contained, typed result returned by one validation workflow run."""

from __future__ import annotations

from pydantic import model_validator

from agent_runtime.workflow.validation.models import (
    FrozenValidationModel,
    InvestigatorReport,
    ValidationExperimentResult,
    ValidationReviewResult,
    ValidationVerdict,
)
from agent_runtime.workflow.validation.report import CompiledValidationReport


class ValidationRunResult(FrozenValidationModel):
    """The canonical experiment, judgment, and deterministic render payload.

    Keeping these artifacts together lets the job store preserve every
    evidence path and render view without relying on workflow-memory state.
    """

    experiment: ValidationExperimentResult
    investigator_reports: tuple[InvestigatorReport, ...] = ()
    verdict: ValidationVerdict
    report: CompiledValidationReport

    @model_validator(mode="after")
    def report_must_match_validation_artifacts(self) -> ValidationRunResult:
        # Reuse the phase-5 contract so a decoded transport payload cannot
        # contain a completed experiment without all three valid reviews.
        ValidationReviewResult(
            experiment=self.experiment,
            investigator_reports=self.investigator_reports,
            verdict=self.verdict,
        )
        if self.report.experiment_id != self.experiment.experiment_id:
            raise ValueError("report experiment_id must match the experiment")
        if self.report.investigator_reports != self.investigator_reports:
            raise ValueError("report investigator reports must match the result")
        if self.report.verdict != self.verdict:
            raise ValueError("report verdict must match the result")
        return self
