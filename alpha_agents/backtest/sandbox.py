"""Backtest-specific sandbox: signal function validation and execution.

Security primitives (AST checks, restricted namespace, forbidden lists)
live in ``alpha_agents.sandbox``.  This module adds:

- ``validate_code``: requires a ``generate_signals(data)`` function.
- ``execute_signal_function``: runs the function and validates its output.
"""

from __future__ import annotations

import ast

import pandas as pd

from alpha_agents.sandbox import (
    build_restricted_namespace,
    execute_in_sandbox,
    validate_ast,
)

SIGNAL_FUNCTION_NAME = "generate_signals"
VALID_SIGNALS = frozenset({"BUY", "SELL", "SHORT", "COVER", "HOLD"})


# ----------------------------------------------------------------------
# Layer 1: Static AST validation (shared + backtest-specific)
# ----------------------------------------------------------------------


def _check_signal_function(tree: ast.Module) -> list[str]:
    """Backtest-specific: require a ``generate_signals`` function with 1 param."""
    violations: list[str] = []
    has_function = False

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == SIGNAL_FUNCTION_NAME:
            has_function = True
            if len(node.args.args) != 1:
                violations.append(
                    f"'{SIGNAL_FUNCTION_NAME}' must accept exactly 1 parameter, "
                    f"got {len(node.args.args)}"
                )

    if not has_function:
        violations.append(f"Missing function definition: '{SIGNAL_FUNCTION_NAME}'")

    return violations


def validate_code(code: str) -> list[str]:
    """Analyze code statically and return a list of violations. Empty = safe."""
    return validate_ast(code, extra_checks=[_check_signal_function])


# ----------------------------------------------------------------------
# Layer 2: Restricted execution + output validation
# ----------------------------------------------------------------------


def execute_signal_function(code: str, data: pd.DataFrame) -> pd.Series:
    """Execute validated code in a restricted namespace and return signals.

    Raises ValueError or TypeError if the output is invalid.
    """
    namespace = build_restricted_namespace()
    execute_in_sandbox(code, namespace)

    fn = namespace.get(SIGNAL_FUNCTION_NAME)
    if fn is None:
        raise ValueError(f"'{SIGNAL_FUNCTION_NAME}' not found after execution")

    result = fn(data)

    _validate_output(result, len(data))

    return result


def _validate_output(result: object, expected_length: int) -> None:
    if not isinstance(result, pd.Series):
        raise TypeError(
            f"generate_signals must return a pd.Series, got {type(result).__name__}"
        )

    if len(result) != expected_length:
        raise ValueError(
            f"Output length {len(result)} does not match input length {expected_length}"
        )

    unique_values = set(result.unique())
    invalid = unique_values - VALID_SIGNALS
    if invalid:
        raise ValueError(f"Invalid signal values: {invalid}")
