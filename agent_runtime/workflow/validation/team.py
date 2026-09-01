"""Job-bound Validation Team assembly and orchestration.

The deterministic experiment runner and investigator calculations deliberately
remain outside agent code. This module binds those capabilities to one job,
enforces experiment-before-investigator sequencing, and gives each review its
own typed-response repair budget.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from typing import Literal

from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.agents import (
    AgentInvocationError,
    AgentResponseValidationError,
    build_direct_agent_config,
    run_agent_with_response_model,
)
from agent_runtime.workflow.backends import SubagentSpec
from agent_runtime.workflow.backends.base import AgentConfigurationError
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
    ParameterComparisonMetric,
    ParameterVariantSpec,
    ToolEvidenceResult,
    ValidationExperimentResult,
    ValidationReviewResult,
    ValidationVerdict,
)
from agent_runtime.workflow.validation.prompts import (
    PERFORMANCE_INVESTIGATOR_INSTRUCTIONS,
    RISK_INVESTIGATOR_INSTRUCTIONS,
    ROBUSTNESS_INVESTIGATOR_INSTRUCTIONS,
    VALIDATION_VERDICT_INSTRUCTIONS,
)
from agent_runtime.workflow.validation.report import (
    compile_core_chart_views,
    compile_investigator_views,
)
from agent_runtime.workflow.validation.references import (
    EvidenceReferenceValidationError,
    validate_investigator_report,
    validate_validation_verdict,
)
from agent_runtime.workflow.validation.specification import (
    build_standard_experiment_spec,
)
from agent_runtime.workflow.validation.tools import ValidationInvestigatorTools

InvestigatorDomain = Literal["performance", "risk", "robustness"]
_INVESTIGATOR_DOMAINS: tuple[InvestigatorDomain, ...] = (
    "performance",
    "risk",
    "robustness",
)
_TOOL_FREE_FALLBACK_LIMITATION = (
    "This investigator completed in tool-free fallback mode after its "
    "tool-enabled attempt failed."
)


class ValidationTeamStateError(RuntimeError):
    """A validation action was attempted in an invalid job-local state."""


class InvestigatorReviewError(RuntimeError):
    """An investigator exhausted both its primary and tool-free fallback paths."""

    def __init__(
        self,
        domain: InvestigatorDomain,
        primary_error: Exception,
        fallback_error: Exception,
    ) -> None:
        super().__init__(
            f"{domain} investigator failed after tool-free fallback: "
            f"primary={type(primary_error).__name__}: {primary_error}; "
            f"fallback={type(fallback_error).__name__}: {fallback_error}"
        )
        self.domain = domain
        self.primary_error = primary_error
        self.fallback_error = fallback_error


class ValidationTeamContext:
    """All validation capabilities bound to exactly one workflow job.

    The orchestrator executes one deterministic, already-frozen specification.
    Investigator tool methods remain unavailable until that runner has produced
    complete evidence, and they all resolve through the same append-only
    :class:`ValidationRunContext`.
    """

    def __init__(
        self,
        *,
        experiment_runner: ValidationExperimentRunner | None = None,
    ) -> None:
        self._experiment_runner = experiment_runner or ValidationExperimentRunner()
        self._experiment: ValidationExperimentResult | None = None
        self._investigator_context: ValidationRunContext | None = None

    @property
    def experiment(self) -> ValidationExperimentResult:
        """Return the current evidence view after deterministic execution."""
        if self._experiment is None:
            raise ValidationTeamStateError(
                "the validation experiment must execute before review"
            )
        if self._investigator_context is None:
            return self._experiment
        return self._investigator_context.result

    @property
    def has_experiment(self) -> bool:
        """Whether deterministic execution has completed for this job."""
        return self._experiment is not None

    def execute_experiment(self, spec: ExperimentSpec) -> ValidationExperimentResult:
        """Execute and record one deterministic, internally built specification."""
        if self._experiment is not None:
            if (
                spec.experiment_id != self._experiment.experiment_id
                or spec.spec_hash != self._experiment.spec_hash
            ):
                raise ValidationTeamStateError(
                    "one validation job cannot execute a second experiment or "
                    "reuse its experiment_id with a different specification"
                )
            return self.experiment

        result = self._experiment_runner.run(spec)
        self._experiment = result
        if result.status == "completed":
            self._investigator_context = ValidationRunContext(result)
        return result

    def calculate_attribution(
        self,
        experiment_id: str,
        dimension: Literal["symbol"] = "symbol",
    ) -> ToolEvidenceResult:
        """Append or reuse realized baseline PnL attribution by symbol."""
        return self._investigator_tools().calculate_attribution(
            experiment_id, dimension
        )

    def calculate_rolling_performance(
        self,
        experiment_id: str,
        window_days: Literal[21, 63, 126] = 63,
    ) -> ToolEvidenceResult:
        """Append or reuse rolling baseline performance for an allowed window."""
        return self._investigator_tools().calculate_rolling_performance(
            experiment_id, window_days
        )

    def calculate_concentration(
        self, experiment_id: str, top_n: int = 5
    ) -> ToolEvidenceResult:
        """Append or reuse top-symbol concentration of absolute realized PnL."""
        return self._investigator_tools().calculate_concentration(experiment_id, top_n)

    def calculate_drawdown_episodes(
        self, experiment_id: str, top_n: int = 5
    ) -> ToolEvidenceResult:
        """Append or reuse the worst completed drawdown episodes."""
        return self._investigator_tools().calculate_drawdown_episodes(
            experiment_id, top_n
        )

    def calculate_tail_metrics(
        self,
        experiment_id: str,
        confidence: Literal[0.9, 0.95, 0.99] = 0.95,
    ) -> ToolEvidenceResult:
        """Append or reuse historical baseline-return tail metrics."""
        return self._investigator_tools().calculate_tail_metrics(
            experiment_id, confidence
        )

    def calculate_worst_periods(
        self,
        experiment_id: str,
        window_days: Literal[5, 21, 63] = 21,
        top_n: int = 5,
    ) -> ToolEvidenceResult:
        """Append or reuse the worst completed rolling baseline periods."""
        return self._investigator_tools().calculate_worst_periods(
            experiment_id, window_days, top_n
        )

    def compare_parameter_variants(
        self,
        experiment_id: str,
        metric: ParameterComparisonMetric = "total_return_pct",
    ) -> ToolEvidenceResult:
        """Compare only variants frozen with this validation experiment."""
        return self._investigator_tools().compare_parameter_variants(
            experiment_id, metric
        )

    def compare_subperiods(
        self,
        experiment_id: str,
        metric: ExecutionComparisonMetric = "sharpe_ratio",
    ) -> ToolEvidenceResult:
        """Compare completed preregistered subperiods for one metric."""
        return self._investigator_tools().compare_subperiods(experiment_id, metric)

    def compare_execution_assumptions(
        self,
        experiment_id: str,
        metric: ExecutionComparisonMetric = "total_return_pct",
    ) -> ToolEvidenceResult:
        """Compare completed execution assumptions for one metric."""
        return self._investigator_tools().compare_execution_assumptions(
            experiment_id, metric
        )

    def summarize_liquidity_costs(self, experiment_id: str) -> ToolEvidenceResult:
        """Summarize completed baseline spread and impact costs by symbol."""
        return self._investigator_tools().summarize_liquidity_costs(experiment_id)

    @property
    def has_parameter_variants(self) -> bool:
        """Whether this completed job has preregistered parameter variants."""
        return bool(
            self._experiment is not None
            and self._experiment.frozen_spec.parameter_variants
        )

    def _investigator_tools(self) -> ValidationInvestigatorTools:
        if self._investigator_context is None:
            raise ValidationTeamStateError(
                "investigator calculations require a completed validation experiment"
            )
        return ValidationInvestigatorTools(self._investigator_context)


def build_validation_subagents(context: ValidationTeamContext) -> list[SubagentSpec]:
    """Build the three validation investigators with job-local capabilities."""
    return [
        SubagentSpec(
            name="performance_investigator",
            description="Interprets performance and attribution results.",
            instructions=PERFORMANCE_INVESTIGATOR_INSTRUCTIONS,
            capabilities=frozenset(),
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
            capabilities=frozenset(),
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
            capabilities=frozenset(),
            custom_tools=_robustness_tools(context),
        ),
    ]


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
    )

    def validate_response(verdict: ValidationVerdict) -> ValidationVerdict:
        return validate_validation_verdict(
            verdict,
            context.experiment,
            reports,
            experiment_id=experiment.experiment_id,
        )

    await _emit_validation_stage("verdict", status="started")
    with trace_client.actor_scope("verdict"):
        verdict = await run_agent_with_response_model(
            config,
            prompt,
            ValidationVerdict,
            response_validator=validate_response,
        )
    await trace_client.emit_artifact(
        "verdict",
        verdict,
        artifact_kind="validation_verdict",
        actor="verdict",
    )
    await _emit_validation_stage("verdict", status="completed")
    return verdict


async def review_validation_experiment(
    context: ValidationTeamContext,
) -> ValidationReviewResult:
    """Return an insufficient verdict or the completed three-review judgment."""
    experiment = context.experiment
    if experiment.status != "completed":
        verdict = ValidationVerdict(
            outcome="INSUFFICIENT_EVIDENCE",
            reasoning="The experiment did not produce complete validation evidence.",
            limitations=(
                experiment.failure.message
                if experiment.failure is not None
                else "Experiment execution did not complete.",
            ),
        )
        await _emit_validation_stage("verdict", status="started")
        await trace_client.emit_artifact(
            "verdict",
            verdict,
            artifact_kind="validation_verdict",
            actor="verdict",
        )
        await _emit_validation_stage("verdict", status="completed")
        return ValidationReviewResult(
            experiment=experiment,
            verdict=verdict,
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
    as_of_date: date | None = None,
    parameter_variants: tuple[ParameterVariantSpec, ...] = (),
    experiment_runner: ValidationExperimentRunner | None = None,
) -> ValidationReviewResult:
    """Execute the standard spec, then review one frozen hypothesis."""
    with trace_client.execution_scope(hypothesis.hypothesis_id):
        return await _run_validation_pipeline(
            hypothesis,
            as_of_date=as_of_date,
            parameter_variants=parameter_variants,
            experiment_runner=experiment_runner,
        )


async def _run_validation_pipeline(
    hypothesis: FrozenHypothesis,
    *,
    as_of_date: date | None = None,
    parameter_variants: tuple[ParameterVariantSpec, ...] = (),
    experiment_runner: ValidationExperimentRunner | None = None,
) -> ValidationReviewResult:
    """Run one validation pipeline inside its trace execution scope."""
    effective_as_of_date = as_of_date or date.today()
    context = ValidationTeamContext(experiment_runner=experiment_runner)
    await _emit_validation_stage("specification", status="started")
    if parameter_variants:
        spec = build_standard_experiment_spec(
            hypothesis,
            effective_as_of_date,
            parameter_variants=parameter_variants,
        )
    else:
        # Preserve the two-argument call for direct jobs and integrations that
        # wrap the standard builder with its legacy signature.
        spec = build_standard_experiment_spec(hypothesis, effective_as_of_date)
    context.execute_experiment(spec)
    await trace_client.emit_artifact(
        "execution",
        _compact_experiment(context.experiment),
        artifact_kind="validation_experiment",
        actor="validation_orchestrator",
    )
    await _emit_validation_stage(
        "specification", status="completed", text=context.experiment.experiment_id
    )
    await _emit_experiment_stages(context.experiment)
    return await review_validation_experiment(context)


def _compact_experiment(experiment: ValidationExperimentResult) -> dict[str, object]:
    """Return the progress-safe experiment surface without raw time series."""
    evidence = experiment.evidence
    return {
        "experiment_id": experiment.experiment_id,
        "hypothesis_id": experiment.hypothesis_id,
        "status": experiment.status,
        "spec_hash": experiment.spec_hash,
        "data_snapshot": (
            experiment.data_snapshot.model_dump(mode="json")
            if experiment.data_snapshot is not None
            else None
        ),
        "warnings": list(experiment.warnings),
        "attempt_history": [
            item.model_dump(mode="json") for item in experiment.attempt_history
        ],
        "failure": (
            experiment.failure.model_dump(mode="json") if experiment.failure else None
        ),
        "performance_metrics": (
            evidence.performance.metrics.model_dump(mode="json") if evidence else None
        ),
        "risk_metrics": (
            evidence.risk.metrics.model_dump(mode="json") if evidence else None
        ),
        "chart_views": (
            [view.model_dump(mode="json") for view in compile_core_chart_views(experiment)]
            if evidence
            else []
        ),
    }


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
    )
    prompt = _investigator_prompt(prompt_context)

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
    try:
        with trace_client.actor_scope(investigator_name):
            report = await run_agent_with_response_model(
                config,
                prompt,
                InvestigatorReport,
                response_validator=validate_response,
            )
    except (
        AgentConfigurationError,
        AgentInvocationError,
        AgentResponseValidationError,
    ) as primary_error:
        report = await _run_tool_free_investigator_fallback(
            context=context,
            domain=domain,
            investigator_name=investigator_name,
            primary_error=primary_error,
            response_validator=validate_response,
        )
    except Exception as exc:
        await _emit_validation_stage(
            investigator_name,
            status="failed",
            actor=investigator_name,
            text=f"error={type(exc).__name__}",
        )
        raise
    # Investigator tools append derived analyses to the job-local context while
    # the agent is running.  Refresh the immutable experiment view before
    # compiling citations so tool-produced evidence is present in the snapshot.
    artifact_experiment = context.experiment
    artifact_payload = report.model_dump(mode="json")
    artifact_payload["views"] = [
        view.model_dump(mode="json")
        for view in compile_investigator_views(artifact_experiment, report)
    ]
    artifact_payload["chart_views"] = [
        view.model_dump(mode="json")
        for view in compile_core_chart_views(artifact_experiment)
        if view.evidence_ref.startswith(f"{report.investigator}.")
    ]
    await trace_client.emit_artifact(
        investigator_name,
        artifact_payload,
        artifact_kind="investigator_report",
        actor=investigator_name,
    )
    await _emit_validation_stage(
        investigator_name,
        status="completed",
        actor=investigator_name,
        text=(
            "mode=tool_free_fallback"
            if _TOOL_FREE_FALLBACK_LIMITATION in report.limitations
            else None
        ),
    )
    return report


async def _run_tool_free_investigator_fallback(
    *,
    context: ValidationTeamContext,
    domain: InvestigatorDomain,
    investigator_name: str,
    primary_error: Exception,
    response_validator,
) -> InvestigatorReport:
    """Retry one failed investigator from refreshed evidence without tools."""
    fallback_stage = f"{investigator_name}_fallback"
    await _emit_validation_stage(
        fallback_stage,
        status="started",
        actor=investigator_name,
        text=f"mode=tool_free; reason={type(primary_error).__name__}",
    )
    prompt_context, instructions, _ = _investigator_inputs(context, domain)
    fallback_config = build_direct_agent_config(
        instructions,
        response_model=InvestigatorReport,
    )
    fallback_prompt = (
        _investigator_prompt(prompt_context)
        + "\n\nNo tools are available on this fallback attempt; use only the "
        "supplied compact evidence."
    )
    try:
        with trace_client.actor_scope(investigator_name):
            report = await run_agent_with_response_model(
                fallback_config,
                fallback_prompt,
                InvestigatorReport,
                max_repairs=0,
                response_validator=response_validator,
            )
    except Exception as fallback_error:
        await _emit_validation_stage(
            fallback_stage,
            status="failed",
            actor=investigator_name,
            text=f"error={type(fallback_error).__name__}",
        )
        await _emit_validation_stage(
            investigator_name,
            status="failed",
            actor=investigator_name,
            text=f"error={type(fallback_error).__name__}",
        )
        raise InvestigatorReviewError(
            domain,
            primary_error,
            fallback_error,
        ) from fallback_error

    await _emit_validation_stage(
        fallback_stage,
        status="completed",
        actor=investigator_name,
        text="mode=tool_free",
    )
    return report.model_copy(
        update={"limitations": (*report.limitations, _TOOL_FREE_FALLBACK_LIMITATION)}
    )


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
        _robustness_tools(context),
    )


def _investigator_prompt(prompt_context: object) -> str:
    """Serialize one compact investigator context into its direct-agent prompt."""
    return (
        "Return one InvestigatorReport JSON object for the supplied compact "
        "context.\n\n## Compact investigator context\n"
        + prompt_context.model_dump_json(indent=2)
    )


def _copy_safe_tools(*tools):
    """Freeze the job-local tool sequence for the selected backend adapter."""
    return tuple(tools)


def _robustness_tools(context: ValidationTeamContext):
    """Expose parameter comparison only for frozen preregistered variants."""
    tools = [
        context.compare_subperiods,
        context.compare_execution_assumptions,
        context.summarize_liquidity_costs,
    ]
    if context.has_parameter_variants:
        tools.insert(0, context.compare_parameter_variants)
    return _copy_safe_tools(*tools)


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
    """Emit provenance-bearing stages after deterministic execution returns."""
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
