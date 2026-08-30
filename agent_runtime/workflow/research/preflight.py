"""Deterministic safety and executability checks before Research discovery.

Preflight is deliberately data-free: it uses a fixed synthetic OHLCV frame and
the existing restricted signal sandbox.  It therefore proves that a proposed
family is safe to execute without acquiring any discovery-period market data.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Awaitable, Callable

import numpy as np
import pandas as pd

from agent_runtime.backtest.sandbox import execute_signal_function, validate_code
from agent_runtime.backtest.symbols import (
    YahooSymbolError,
    resolve_yahoo_symbol,
    resolve_yahoo_symbols,
)
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client
from agent_runtime.workflow.research.models import (
    PreflightConfigurationReport,
    PreflightFamilyReport,
    PreflightFamilyStatus,
    PreflightOutcome,
    ResearchTeamInput,
    StrategyFamilySpec,
    StrategyPreflightReport,
    StrategyResearchResult,
    ThesisResearchResult,
)
from agent_runtime.workflow.research.specification import freeze_strategy_family
from agent_runtime.workflow.research.team import run_strategy_researcher


_SYNTHETIC_ROW_COUNT = 96

StrategyResearcher = Callable[
    [ResearchTeamInput, ThesisResearchResult, tuple[str, ...], StrategyResearchResult],
    Awaitable[StrategyResearchResult],
]


class _ParameterAccesses(ast.NodeVisitor):
    """Collect only explicit string-key accesses to the parameters mapping."""

    def __init__(self) -> None:
        self.static_keys: set[str] = set()
        self.dynamic_accesses: list[str] = []
        self._parents: dict[int, ast.AST] = {}

    def index_parents(self, tree: ast.AST) -> None:
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                self._parents[id(child)] = parent

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if _is_parameters_name(node.value):
            key = _literal_string(node.slice)
            if key is None:
                self.dynamic_accesses.append("parameters[...]")
            else:
                self.static_keys.add(key)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if (
            isinstance(node.func, ast.Attribute)
            and _is_parameters_name(node.func.value)
        ):
            if node.func.attr == "get" and node.args:
                key = _literal_string(node.args[0])
                if key is None:
                    self.dynamic_accesses.append("parameters.get(...)")
                else:
                    self.static_keys.add(key)
            else:
                self.dynamic_accesses.append(f"parameters.{node.func.attr}(...)")
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id != "parameters":
            return
        parent = self._parents.get(id(node))
        if (
            isinstance(parent, ast.Subscript)
            and parent.value is node
            or isinstance(parent, ast.Attribute)
            and parent.value is node
        ):
            return
        self.dynamic_accesses.append("parameters")


def extract_static_parameter_keys(code: str) -> tuple[frozenset[str], tuple[str, ...]]:
    """Return literal parameter keys and deterministic dynamic-access errors.

    Strategy code may address a parameter as ``parameters[\"name\"]`` or
    ``parameters.get(\"name\")``.  Iteration, map copies, dynamic subscripts,
    and all other mapping methods make the required parameter surface unknown,
    so they are rejected before a dry-run.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        # ``validate_code`` owns syntax diagnostics.  Avoid a second, less
        # useful parse message while preserving a total helper for callers.
        return frozenset(), ()

    accesses = _ParameterAccesses()
    accesses.index_parents(tree)
    accesses.visit(tree)
    dynamic = tuple(dict.fromkeys(accesses.dynamic_accesses))
    return frozenset(accesses.static_keys), dynamic


def preflight_strategy_research(
    strategy_result: StrategyResearchResult,
) -> StrategyPreflightReport:
    """Check each proposed baseline and sensitivity without acquiring market data."""
    family_reports = tuple(
        _preflight_family(family) for family in strategy_result.families
    )
    return StrategyPreflightReport(
        families=family_reports,
        outcome=(
            PreflightOutcome.REPAIR_REQUIRED
            if any(
                family.status is PreflightFamilyStatus.REJECTED
                for family in family_reports
            )
            else PreflightOutcome.COMPLETED
        ),
    )


def preflight_strategy_result(
    strategy_result: StrategyResearchResult,
) -> StrategyPreflightReport:
    """Compatibility-friendly concise name for :func:`preflight_strategy_research`."""
    return preflight_strategy_research(strategy_result)


async def run_strategy_preflight(
    research_input: ResearchTeamInput,
    thesis_result: ThesisResearchResult,
    strategy_result: StrategyResearchResult,
    *,
    strategy_researcher: StrategyResearcher | None = None,
) -> StrategyPreflightReport:
    """Preflight one result and allow exactly one same-agent repair attempt.

    The repair occurs before the discovery runner exists or any market-data
    request can be made.  It receives the complete original strategy artifact
    plus only the deterministic preflight errors; no result, snapshot, or
    external evidence can influence the regenerated families.
    """
    await _emit_preflight_stage("started")
    initial_report = preflight_strategy_research(strategy_result)
    repair_errors = _repair_errors(initial_report)
    if not repair_errors:
        await _emit_preflight_stage("completed")
        return initial_report

    await _emit_preflight_stage("repair_started")
    researcher = strategy_researcher or _default_strategy_researcher
    try:
        repaired_result = await researcher(
            research_input,
            thesis_result,
            repair_errors,
            strategy_result,
        )
        repaired_report = preflight_strategy_research(repaired_result)
    except Exception:
        await _emit_preflight_stage("failed")
        raise

    report = repaired_report.model_copy(
        update={
            "outcome": (
                PreflightOutcome.COMPLETED
                if repaired_report.accepted_families
                else PreflightOutcome.INSUFFICIENT_RESEARCH_EVIDENCE
            ),
            "repair_attempted": True,
            "initial_repair_errors": repair_errors,
        }
    )
    await _emit_preflight_stage("completed")
    return report


def _preflight_family(family: StrategyFamilySpec) -> PreflightFamilyReport:
    family = _normalize_scalar_parameter_value_access(family)
    family, symbol_errors = _normalize_family_symbols(family)
    family_errors = [*symbol_errors, *_family_contract_errors(family)]
    static_errors = validate_code(family.strategy_code)
    family_errors.extend(static_errors)
    family_errors.extend(_parameterized_lookahead_errors(family.strategy_code))

    parameter_keys, dynamic_accesses = extract_static_parameter_keys(
        family.strategy_code
    )
    for access in dynamic_accesses:
        family_errors.append(
            "strategy_code dynamically addresses parameters via "
            f"{access}; use a literal string key instead"
        )

    parameter_sets = (family.baseline, *family.sensitivity_variants)
    configuration_reports: list[PreflightConfigurationReport] = []
    valid_variants = []
    rejected_variants: list[str] = []
    for parameter_set in parameter_sets:
        errors = _configuration_errors(
            family,
            parameter_set_id=parameter_set.parameter_set_id,
            declared_keys=frozenset(parameter_set.parameters),
            referenced_keys=parameter_keys,
            may_execute=not static_errors and not dynamic_accesses,
        )
        configuration_reports.append(
            PreflightConfigurationReport(
                parameter_set_id=parameter_set.parameter_set_id,
                errors=tuple(_unique(errors)),
            )
        )

        if parameter_set.parameter_set_id != "baseline" and not errors:
            valid_variants.append(parameter_set)
        elif parameter_set.parameter_set_id != "baseline" and errors:
            rejected_variants.append(parameter_set.parameter_set_id)

    family_errors = _unique(family_errors)
    baseline_errors = next(
        report.errors
        for report in configuration_reports
        if report.parameter_set_id == "baseline"
    )
    if family_errors or baseline_errors:
        return PreflightFamilyReport(
            family_id=family.family_id,
            status=PreflightFamilyStatus.REJECTED,
            family_errors=tuple(family_errors),
            configurations=tuple(configuration_reports),
        )

    surviving_family = family.model_copy(
        update={"sensitivity_variants": tuple(valid_variants)}
    )
    frozen_family = freeze_strategy_family(surviving_family)
    return PreflightFamilyReport(
        family_id=family.family_id,
        status=PreflightFamilyStatus.ACCEPTED,
        configurations=tuple(
            report for report in configuration_reports if not report.errors
        ),
        frozen_family=frozen_family,
        rejected_variants=tuple(rejected_variants),
    )


def _normalize_scalar_parameter_value_access(
    family: StrategyFamilySpec,
) -> StrategyFamilySpec:
    """Unwrap the JSON metadata accessor from otherwise valid strategy code.

    ``StrategyParameterSet`` serializes a parameter as a metadata object, while
    the restricted signal runtime receives its raw scalar value.  Some generated
    code carries the response shape into execution as ``parameters["name"]["value"]``.
    Normalize only that literal pattern; all other source stays agent-authored
    and proceeds through the normal static and execution checks unchanged.
    """
    try:
        tree = ast.parse(family.strategy_code)
    except SyntaxError:
        # ``validate_code`` owns syntax diagnostics.
        return family

    normalizer = _ScalarParameterValueAccessNormalizer()
    normalized_tree = normalizer.visit(tree)
    if not normalizer.changed:
        return family

    ast.fix_missing_locations(normalized_tree)
    return family.model_copy(update={"strategy_code": ast.unparse(normalized_tree)})


class _ScalarParameterValueAccessNormalizer(ast.NodeTransformer):
    """Replace ``parameters["name"]["value"]`` with scalar access only."""

    def __init__(self) -> None:
        self.changed = False

    def visit_Subscript(self, node: ast.Subscript) -> ast.AST:
        node = self.generic_visit(node)
        if _literal_string(node.slice) != "value":
            return node
        if not isinstance(node.value, ast.Subscript):
            return node
        if not _is_parameters_name(node.value.value):
            return node
        if _literal_string(node.value.slice) is None:
            return node

        self.changed = True
        return ast.copy_location(node.value, node)


def _family_contract_errors(family: StrategyFamilySpec) -> list[str]:
    errors: list[str] = []
    if family.family_hash is not None:
        errors.append("family_hash is runtime-owned and must be absent before preflight")

    if family.warmup_trading_days < 0:
        errors.append("warmup_trading_days must be non-negative")
    if family.max_positions <= 0:
        errors.append("max_positions must be positive")
    if family.max_positions > len(family.universe):
        errors.append("max_positions cannot exceed universe size")

    values_by_set = tuple(
        tuple(
            (name, parameter.value)
            for name, parameter in sorted(parameter_set.parameters.items())
        )
        for parameter_set in (family.baseline, *family.sensitivity_variants)
    )
    if len(values_by_set) != len(set(values_by_set)):
        errors.append("baseline and sensitivity parameter bundles must be distinct")
    return errors


def _normalize_family_symbols(
    family: StrategyFamilySpec,
) -> tuple[StrategyFamilySpec, tuple[str, ...]]:
    """Resolve provider symbols before contract validation and hashing."""
    errors: list[str] = []
    try:
        universe = resolve_yahoo_symbols(family.universe)
    except YahooSymbolError as error:
        universe = family.universe
        errors.append(f"universe {error}")
    try:
        benchmark = resolve_yahoo_symbol(family.benchmark)
    except YahooSymbolError as error:
        benchmark = family.benchmark
        errors.append(f"benchmark {error}")
    return (
        family.model_copy(update={"universe": universe, "benchmark": benchmark}),
        tuple(errors),
    )


def _configuration_errors(
    family: StrategyFamilySpec,
    *,
    parameter_set_id: str,
    declared_keys: frozenset[str],
    referenced_keys: frozenset[str],
    may_execute: bool,
) -> list[str]:
    errors: list[str] = []
    for key in sorted(referenced_keys - declared_keys):
        errors.append(
            f"parameter '{key}' is referenced by strategy_code but missing from "
            f"the {parameter_set_id} parameter set"
        )
    for key in sorted(declared_keys - referenced_keys):
        errors.append(
            f"parameter '{key}' is declared in the {parameter_set_id} parameter "
            "set but is not referenced by strategy_code"
        )
    if errors or not may_execute:
        return errors

    parameters = {
        name: parameter.value
        for name, parameter in next(
            item.parameters
            for item in (family.baseline, *family.sensitivity_variants)
            if item.parameter_set_id == parameter_set_id
        ).items()
    }
    try:
        execute_signal_function(
            family.strategy_code,
            synthetic_ohlcv_data(),
            parameters,
        )
    except Exception as error:  # deterministic sandbox failures are report data.
        errors.append(
            f"dry-run failed for {parameter_set_id}: strategy_code receives one "
            "symbol's pandas DataFrame (not a symbol mapping) and must return a "
            f"same-length pandas Series; {error}"
        )
    return errors


def synthetic_ohlcv_data() -> pd.DataFrame:
    """Build a fixed per-symbol daily OHLCV frame used only for preflight."""
    index = np.arange(_SYNTHETIC_ROW_COUNT, dtype=float)
    close = 100.0 + index * 0.35 + np.sin(index / 4.0)
    dates = pd.bdate_range("2020-01-02", periods=_SYNTHETIC_ROW_COUNT).date
    return pd.DataFrame(
        {
            "date": dates,
            "open": close - 0.2,
            "high": close + 0.6,
            "low": close - 0.7,
            "close": close,
            "adj_close": close * (1.0 + index / 100_000.0),
            "volume": (1_000_000 + index * 1_000).astype(int),
        }
    )


def _repair_errors(report: StrategyPreflightReport) -> tuple[str, ...]:
    messages: list[str] = []
    for family in report.families:
        if family.status is PreflightFamilyStatus.ACCEPTED:
            continue
        for error in family.family_errors:
            messages.append(f"family '{family.family_id}': {error}")
        for configuration in family.configurations:
            for error in configuration.errors:
                messages.append(
                    f"family '{family.family_id}', "
                    f"{configuration.parameter_set_id}: {error}"
                )
    return tuple(_unique(messages))


async def _default_strategy_researcher(
    research_input: ResearchTeamInput,
    thesis_result: ThesisResearchResult,
    repair_errors: tuple[str, ...],
    previous_result: StrategyResearchResult,
) -> StrategyResearchResult:
    return await run_strategy_researcher(
        research_input,
        thesis_result,
        preflight_errors=repair_errors,
        previous_result=previous_result,
    )


async def _emit_preflight_stage(status: str) -> None:
    await trace_client.emit(
        TraceEvent(
            kind="workflow_stage",
            actor="strategy_preflight",
            name="strategy_preflight",
            text=status,
        )
    )


def _is_parameters_name(node: ast.AST) -> bool:
    return isinstance(node, ast.Name) and node.id == "parameters"


def _literal_string(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _parameterized_lookahead_errors(code: str) -> list[str]:
    """Reject forward shifts whose magnitude is an expression, not a literal.

    The shared sandbox already rejects ``shift(-1)``.  A Strategy Researcher
    can express the same look-ahead as ``shift(-parameters[\"window\"])``;
    catch that form here so the deterministic failure is attributed before the
    synthetic execution path.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Attribute) or node.func.attr != "shift":
            continue
        value = (
            node.args[0]
            if node.args
            else next(
                (
                    keyword.value
                    for keyword in node.keywords
                    if keyword.arg == "periods"
                ),
                None,
            )
        )
        if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
            return ["Negative shift is future-looking and is not allowed."]
    return []


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))
