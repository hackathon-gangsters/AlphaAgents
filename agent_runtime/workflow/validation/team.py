"""Job-bound Validation Team assembly and orchestration.

The deterministic experiment runner and investigator calculations deliberately
remain outside agent code.  This module binds those capabilities to one job,
enforces the planner-before-investigator transition, and gives each review its
own typed-response repair budget.
"""

from __future__ import annotations

import asyncio
import json
from typing import Literal

from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.agents import (
    SubagentSpec,
    build_direct_agent_config,
    copy_safe_custom_tool,
    run_agent,
    run_agent_with_response_model,
)
from agent_runtime.workflow.trace_client import TRACE_HOOKS
from agent_runtime.workflow.validation.context import ValidationRunContext
from agent_runtime.workflow.validation.contexts import (
    build_performance_context,
    build_risk_context,
    build_robustness_context,
)
from agent_runtime.workflow.validation.experiment import ValidationExperimentRunner
from agent_runtime.workflow.validation.models import (
    ExecutionComparisonMetric,
    ExperimentSpec,
    FrozenHypothesis,
    InvestigatorReport,
    ToolEvidenceResult,
    ValidationExperimentResult,
    ValidationReviewResult,
    ValidationVerdict,
)
from agent_runtime.workflow.validation.prompts import (
    EXPERIMENT_PLANNER_INSTRUCTIONS,
    PERFORMANCE_INVESTIGATOR_INSTRUCTIONS,
    RISK_INVESTIGATOR_INSTRUCTIONS,
    ROBUSTNESS_INVESTIGATOR_INSTRUCTIONS,
    VALIDATION_VERDICT_INSTRUCTIONS,
)
from agent_runtime.workflow.validation.references import (
    EvidenceReferenceValidationError,
    validate_investigator_report,
    validate_validation_verdict,
)
from agent_runtime.workflow.validation.tools import ValidationInvestigatorTools

InvestigatorDomain = Literal["performance", "risk", "robustness"]
_INVESTIGATOR_DOMAINS: tuple[InvestigatorDomain, ...] = (
    "performance",
    "risk",
    "robustness",
)


class ValidationTeamStateError(RuntimeError):
    """A validation action was attempted in an invalid job-local state."""


class ValidationPlanningError(RuntimeError):
    """The planner did not execute a valid experiment within its repair budget."""

    def __init__(self, attempts: int, error: str) -> None:
        super().__init__(
            f"experiment planner did not produce an executed experiment after "
            f"{attempts} attempt(s): {error}"
        )
        self.attempts = attempts
        self.error = error


class ValidationTeamContext:
    """All validation capabilities bound to exactly one workflow job.

    The planner is the only entrypoint that can invoke the deterministic
    experiment runner.  Investigator tool methods remain unavailable until that
    runner has produced complete evidence, and they all resolve through the
    same append-only :class:`ValidationRunContext`.
    """

    def __init__(
        self,
        *,
        hypothesis: FrozenHypothesis | None = None,
        experiment_runner: ValidationExperimentRunner | None = None,
        max_planning_attempts: int = 3,
    ) -> None:
        if max_planning_attempts < 1:
            raise ValueError("max_planning_attempts must be at least one")
        self._hypothesis = hypothesis
        self._experiment_runner = experiment_runner or ValidationExperimentRunner()
        self._max_planning_attempts = max_planning_attempts
        self._planner_attempts = 0
        self._experiment: ValidationExperimentResult | None = None
        self._investigator_context: ValidationRunContext | None = None

    @property
    def hypothesis(self) -> FrozenHypothesis | None:
        """Return the read-only upstream handoff, if one was supplied."""
        return self._hypothesis

    @property
    def experiment(self) -> ValidationExperimentResult:
        """Return the current evidence view after planner execution."""
        if self._experiment is None:
            raise ValidationTeamStateError(
                "the experiment planner must execute an experiment before review"
            )
        if self._investigator_context is None:
            return self._experiment
        return self._investigator_context.result

    @property
    def has_experiment(self) -> bool:
        """Whether the planner has completed its deterministic tool call."""
        return self._experiment is not None

    @property
    def planner_attempts(self) -> int:
        """Number of valid-schema planner tool calls made for this job."""
        return self._planner_attempts

    @property
    def max_planning_attempts(self) -> int:
        """Maximum planner calls permitted before the job must stop planning."""
        return self._max_planning_attempts

    def run_validation_experiment(self, spec: ExperimentSpec) -> dict[str, object]:
        """Planner-only custom tool that executes and records one frozen spec.

        Returning JSON-safe data keeps this method compatible with the
        Antigravity custom-tool boundary while ``experiment`` retains the typed
        immutable result for Python orchestration.
        """
        if self._experiment is not None:
            if (
                spec.experiment_id != self._experiment.experiment_id
                or spec.spec_hash != self._experiment.spec_hash
            ):
                raise ValidationTeamStateError(
                    "one validation job cannot execute a second experiment or "
                    "reuse its experiment_id with a different specification"
                )
            return self.experiment.model_dump(mode="json")

        if self._planner_attempts >= self._max_planning_attempts:
            raise ValidationTeamStateError(
                "experiment planner exhausted its bounded planning-attempt budget"
            )
        self._planner_attempts += 1
        self._validate_hypothesis_handoff(spec)
        result = self._experiment_runner.run(spec)
        self._experiment = result
        if result.status == "completed":
            self._investigator_context = ValidationRunContext(result)
        return result.model_dump(mode="json")

    def calculate_attribution(
        self,
        experiment_id: str,
        dimension: Literal["symbol"] = "symbol",
    ) -> ToolEvidenceResult:
        return self._investigator_tools().calculate_attribution(
            experiment_id, dimension
        )

    def calculate_rolling_performance(
        self,
        experiment_id: str,
        window_days: Literal[21, 63, 126] = 63,
    ) -> ToolEvidenceResult:
        return self._investigator_tools().calculate_rolling_performance(
            experiment_id, window_days
        )

    def calculate_concentration(
        self, experiment_id: str, top_n: int = 5
    ) -> ToolEvidenceResult:
        return self._investigator_tools().calculate_concentration(experiment_id, top_n)

    def calculate_drawdown_episodes(
        self, experiment_id: str, top_n: int = 5
    ) -> ToolEvidenceResult:
        return self._investigator_tools().calculate_drawdown_episodes(
            experiment_id, top_n
        )

    def calculate_tail_metrics(
        self,
        experiment_id: str,
        confidence: Literal[0.9, 0.95, 0.99] = 0.95,
    ) -> ToolEvidenceResult:
        return self._investigator_tools().calculate_tail_metrics(
            experiment_id, confidence
        )

    def calculate_worst_periods(
        self,
        experiment_id: str,
        window_days: Literal[5, 21, 63] = 21,
        top_n: int = 5,
    ) -> ToolEvidenceResult:
        return self._investigator_tools().calculate_worst_periods(
            experiment_id, window_days, top_n
        )

    def compare_parameter_variants(
        self,
        experiment_id: str,
        metric: ExecutionComparisonMetric = "total_return_pct",
    ) -> ToolEvidenceResult:
        return self._investigator_tools().compare_parameter_variants(
            experiment_id, metric
        )

    def compare_subperiods(
        self,
        experiment_id: str,
        metric: ExecutionComparisonMetric = "sharpe_ratio",
    ) -> ToolEvidenceResult:
        return self._investigator_tools().compare_subperiods(experiment_id, metric)

    def compare_execution_assumptions(
        self,
        experiment_id: str,
        metric: ExecutionComparisonMetric = "total_return_pct",
    ) -> ToolEvidenceResult:
        return self._investigator_tools().compare_execution_assumptions(
            experiment_id, metric
        )

    def _investigator_tools(self) -> ValidationInvestigatorTools:
        if self._investigator_context is None:
            raise ValidationTeamStateError(
                "investigator calculations require a completed validation experiment"
            )
        return ValidationInvestigatorTools(self._investigator_context)

    def _validate_hypothesis_handoff(self, spec: ExperimentSpec) -> None:
        """Reject a planner attempt that alters supplied frozen hypothesis fields."""
        hypothesis = self._hypothesis
        if hypothesis is None:
            return
        mismatches: list[str] = []
        for field_name in (
            "hypothesis_id",
            "hypothesis_version",
            "universe",
            "benchmark",
        ):
            if getattr(spec, field_name) != getattr(hypothesis, field_name):
                mismatches.append(field_name)
        if spec.baseline_parameters != hypothesis.parameters:
            mismatches.append("baseline_parameters")
        if mismatches:
            raise ValidationTeamStateError(
                "experiment spec changes frozen hypothesis field(s): "
                + ", ".join(mismatches)
            )


def build_validation_subagents(context: ValidationTeamContext) -> list[SubagentSpec]:
    """Build the four validation subagents with job-local capabilities only."""
    return [
        SubagentSpec(
            name="experiment_planner",
            description="Plans and executes a frozen validation experiment.",
            instructions=EXPERIMENT_PLANNER_INSTRUCTIONS,
            tools=(),
            custom_tools=_copy_safe_tools(context.run_validation_experiment),
        ),
        SubagentSpec(
            name="performance_investigator",
            description="Interprets performance and attribution results.",
            instructions=PERFORMANCE_INVESTIGATOR_INSTRUCTIONS,
            tools=(),
            custom_tools=_copy_safe_tools(
                context.calculate_attribution,
                context.calculate_rolling_performance,
                context.calculate_concentration,
            ),
        ),
        SubagentSpec(
            name="risk_investigator",
            description="Interprets risk and drawdown results.",
            instructions=RISK_INVESTIGATOR_INSTRUCTIONS,
            tools=(),
            custom_tools=_copy_safe_tools(
                context.calculate_drawdown_episodes,
                context.calculate_tail_metrics,
                context.calculate_worst_periods,
            ),
        ),
        SubagentSpec(
            name="robustness_investigator",
            description="Interprets preregistered robustness results.",
            instructions=ROBUSTNESS_INVESTIGATOR_INSTRUCTIONS,
            tools=(),
            custom_tools=_copy_safe_tools(
                context.compare_parameter_variants,
                context.compare_subperiods,
                context.compare_execution_assumptions,
            ),
        ),
    ]


async def run_experiment_planner(
    context: ValidationTeamContext,
    hypothesis: FrozenHypothesis,
    *,
    max_repairs: int = 2,
) -> ValidationExperimentResult:
    """Ask the job-bound planner to execute exactly one experiment.

    Each agent attempt can correct an invalid tool invocation itself.  If it
    returns without executing, Python gives it two focused repair attempts; no
    investigator can run during that interval because the context has no
    completed experiment.
    """
    if max_repairs < 0:
        raise ValueError("max_repairs must be non-negative")
    if context.hypothesis is not None and context.hypothesis != hypothesis:
        raise ValidationTeamStateError(
            "the planner hypothesis must match the job-bound frozen hypothesis"
        )
    config = build_direct_agent_config(
        EXPERIMENT_PLANNER_INSTRUCTIONS,
        custom_tools=_copy_safe_tools(context.run_validation_experiment),
        hooks=TRACE_HOOKS,
    )
    base_prompt = (
        "Create and execute one validation experiment for this frozen hypothesis. "
        "Call run_validation_experiment with the complete ExperimentSpec before "
        "returning.\n\n## Frozen hypothesis\n" + hypothesis.model_dump_json(indent=2)
    )
    prompt = base_prompt
    last_error = "planner returned without calling run_validation_experiment"
    attempt_limit = min(max_repairs + 1, context.max_planning_attempts)
    for attempt in range(attempt_limit):
        try:
            await run_agent(config, prompt)
        except Exception as exc:  # noqa: BLE001 - bounded model-call boundary.
            last_error = f"{type(exc).__name__}: {exc}"
        if context.has_experiment:
            return context.experiment
        if attempt < attempt_limit - 1:
            prompt = (
                f"{base_prompt}\n\nThe previous planning attempt did not execute a "
                "valid experiment. Correct the specification and call the custom "
                f"tool now. Failure: {last_error}"
            )
    raise ValidationPlanningError(attempt_limit, last_error)


async def run_investigator_reviews(
    context: ValidationTeamContext,
) -> tuple[InvestigatorReport, ...]:
    """Run the three domain reviews concurrently after complete execution only."""
    experiment = context.experiment
    if experiment.status != "completed":
        return ()
    reports = await asyncio.gather(
        *(_run_investigator_review(context, domain) for domain in _INVESTIGATOR_DOMAINS)
    )
    return tuple(reports)


async def synthesize_validation_verdict(
    context: ValidationTeamContext,
    reports: tuple[InvestigatorReport, ...],
) -> ValidationVerdict:
    """Use completed reports and canonical paths, never raw series, for judgment."""
    experiment = context.experiment
    if experiment.status != "completed":
        raise ValidationTeamStateError(
            "a validation verdict cannot be synthesized before complete execution"
        )
    if {report.investigator for report in reports} != set(_INVESTIGATOR_DOMAINS):
        raise ValidationTeamStateError(
            "a validation verdict requires all three investigator reports"
        )

    prompt = (
        "Return one ValidationVerdict JSON object.\n\n## Investigator reports\n"
        + _json_payload([report.model_dump(mode="json") for report in reports])
        + "\n\n## Evidence references cited by those reports\n"
        + _json_payload(_report_evidence_references(reports))
    )
    config = build_direct_agent_config(
        VALIDATION_VERDICT_INSTRUCTIONS,
        response_model=ValidationVerdict,
        hooks=TRACE_HOOKS,
    )

    def validate_response(verdict: ValidationVerdict) -> ValidationVerdict:
        return validate_validation_verdict(
            verdict,
            context.experiment,
            reports,
            experiment_id=experiment.experiment_id,
        )

    await _emit_validation_stage("verdict", status="started")
    verdict = await run_agent_with_response_model(
        config,
        prompt,
        ValidationVerdict,
        response_validator=validate_response,
    )
    await _emit_validation_stage("verdict", status="completed")
    return verdict


async def review_validation_experiment(
    context: ValidationTeamContext,
) -> ValidationReviewResult:
    """Return an insufficient verdict or the completed three-review judgment."""
    experiment = context.experiment
    if experiment.status != "completed":
        return ValidationReviewResult(
            experiment=experiment,
            verdict=ValidationVerdict(
                outcome="INSUFFICIENT_EVIDENCE",
                reasoning="The experiment did not produce complete validation evidence.",
                limitations=(
                    experiment.failure.message
                    if experiment.failure is not None
                    else "Experiment execution did not complete.",
                ),
            ),
        )

    reports = await run_investigator_reviews(context)
    verdict = await synthesize_validation_verdict(context, reports)
    return ValidationReviewResult(
        experiment=context.experiment,
        investigator_reports=reports,
        verdict=verdict,
    )


async def run_validation_pipeline(
    hypothesis: FrozenHypothesis,
    *,
    experiment_runner: ValidationExperimentRunner | None = None,
) -> ValidationReviewResult:
    """Run the Phase-5 planner, reviews, and verdict for one frozen hypothesis."""
    context = ValidationTeamContext(
        hypothesis=hypothesis,
        experiment_runner=experiment_runner,
    )
    await _emit_validation_stage("planning", status="started")
    await run_experiment_planner(context, hypothesis)
    await _emit_validation_stage(
        "planning", status="completed", text=context.experiment.experiment_id
    )
    await _emit_experiment_stages(context.experiment)
    return await review_validation_experiment(context)


async def _run_investigator_review(
    context: ValidationTeamContext,
    domain: InvestigatorDomain,
) -> InvestigatorReport:
    experiment = context.experiment
    if experiment.status != "completed":
        raise ValidationTeamStateError(
            "investigators require a completed validation experiment"
        )
    prompt_context, instructions, custom_tools = _investigator_inputs(context, domain)
    config = build_direct_agent_config(
        instructions,
        custom_tools=custom_tools,
        response_model=InvestigatorReport,
        hooks=TRACE_HOOKS,
    )
    prompt = (
        "Return one InvestigatorReport JSON object for the supplied compact "
        "context.\n\n## Compact investigator context\n"
        + prompt_context.model_dump_json(indent=2)
    )

    def validate_response(report: InvestigatorReport) -> InvestigatorReport:
        if report.investigator != domain:
            raise EvidenceReferenceValidationError(
                f"expected a {domain} investigator report, got {report.investigator}"
            )
        return validate_investigator_report(
            report,
            context.experiment,
            experiment_id=experiment.experiment_id,
        )

    investigator_name = f"{domain}_investigator"
    await _emit_validation_stage(
        investigator_name,
        status="started",
        actor=investigator_name,
    )
    report = await run_agent_with_response_model(
        config,
        prompt,
        InvestigatorReport,
        response_validator=validate_response,
    )
    await _emit_validation_stage(
        investigator_name,
        status="completed",
        actor=investigator_name,
    )
    return report


def _investigator_inputs(
    context: ValidationTeamContext,
    domain: InvestigatorDomain,
):
    experiment = context.experiment
    if domain == "performance":
        return (
            build_performance_context(
                experiment, experiment_id=experiment.experiment_id
            ),
            PERFORMANCE_INVESTIGATOR_INSTRUCTIONS,
            _copy_safe_tools(
                context.calculate_attribution,
                context.calculate_rolling_performance,
                context.calculate_concentration,
            ),
        )
    if domain == "risk":
        return (
            build_risk_context(experiment, experiment_id=experiment.experiment_id),
            RISK_INVESTIGATOR_INSTRUCTIONS,
            _copy_safe_tools(
                context.calculate_drawdown_episodes,
                context.calculate_tail_metrics,
                context.calculate_worst_periods,
            ),
        )
    return (
        build_robustness_context(experiment, experiment_id=experiment.experiment_id),
        ROBUSTNESS_INVESTIGATOR_INSTRUCTIONS,
        _copy_safe_tools(
            context.compare_parameter_variants,
            context.compare_subperiods,
            context.compare_execution_assumptions,
        ),
    )


def _copy_safe_tools(*tools):
    """Keep job-local tool owners shared across Antigravity config copies."""
    return tuple(copy_safe_custom_tool(tool) for tool in tools)


def _json_payload(value: object) -> str:
    """Serialize prompt data consistently without exposing model internals."""
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


def _report_evidence_references(reports: tuple[InvestigatorReport, ...]) -> list[str]:
    """Return the exact evidence surface available to verdict synthesis."""
    return sorted(
        {
            reference
            for report in reports
            for conclusion in report.conclusions
            for reference in conclusion.evidence_refs
        }
    )


async def _emit_experiment_stages(experiment: ValidationExperimentResult) -> None:
    """Emit provenance-bearing stages after the planner-owned tool returns.

    The custom tool is synchronous at the Antigravity boundary, so it cannot
    directly await the trace collector.  Its immutable result carries the
    completed attempt history; emitting immediately afterwards preserves every
    stage without giving the child workflow Redis access.
    """
    data_hash = (
        experiment.data_snapshot.data_hash
        if experiment.data_snapshot is not None
        else "unavailable"
    )
    for phase in ("acquisition", "execution"):
        attempts = [item for item in experiment.attempt_history if item.phase == phase]
        status = (
            "completed"
            if any(item.status == "succeeded" for item in attempts)
            else "failed"
        )
        await _emit_validation_stage(
            phase,
            status=status,
            text=f"attempts={len(attempts)}; data_hash={data_hash}",
        )


async def _emit_validation_stage(
    stage: str,
    *,
    status: Literal["started", "completed", "failed"],
    actor: str = "validation_orchestrator",
    text: str | None = None,
) -> None:
    """Best-effort lifecycle event for deterministic workflow observability."""
    detail = status if text is None else f"{status}; {text}"
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor=actor,
            name=stage,
            text=detail,
        )
    )
