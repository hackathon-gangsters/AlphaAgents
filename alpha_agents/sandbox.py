"""Shared sandbox primitives for restricted Python code execution.

This module provides domain-agnostic security primitives used by both
the backtest signal sandbox and the analysis code executor:

- AST validation (forbidden calls, imports, module access)
- Restricted namespace construction (pd, np, safe builtins only)
- Sandboxed exec wrapper
"""

from __future__ import annotations

import ast
import builtins
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

FORBIDDEN_CALLS = frozenset(
    {
        "exec",
        "eval",
        "open",
        "compile",
        "__import__",
        "input",
        "breakpoint",
        "getattr",
        "setattr",
        "delattr",
    }
)

FORBIDDEN_MODULES = frozenset(
    {
        "os",
        "sys",
        "subprocess",
        "shutil",
        "pathlib",
        "socket",
        "http",
        "urllib",
        "ctypes",
        "importlib",
    }
)

ALLOWED_BUILTINS = {
    "range",
    "len",
    "max",
    "min",
    "abs",
    "round",
    "enumerate",
    "zip",
    "map",
    "filter",
    "sorted",
    "reversed",
    "any",
    "all",
    "sum",
    "list",
    "dict",
    "tuple",
    "set",
    "frozenset",
    "int",
    "float",
    "str",
    "bool",
    "isinstance",
    "type",
    "True",
    "False",
    "None",
    "print",
    "repr",
    "ValueError",
    "TypeError",
    "KeyError",
    "IndexError",
    "ZeroDivisionError",
    "StopIteration",
    "Exception",
}


def _get_call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def validate_ast(
    code: str,
    extra_checks: list[Callable[[ast.Module], list[str]]] | None = None,
) -> list[str]:
    """AST-validate code for forbidden calls, imports, and module access.

    Runs the shared security checks plus any *extra_checks* callbacks
    for domain-specific validation (e.g. requiring a ``generate_signals``
    function).  Returns a list of violations (empty means safe).
    """
    violations: list[str] = []

    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"Syntax error: {e}"]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                violations.append(
                    f"Import not allowed: 'import {alias.name}', pandas and numpy are already imported as pd and np"
                )

        elif isinstance(node, ast.ImportFrom):
            violations.append(
                f"Import not allowed: 'from {node.module} import ...', pandas and numpy are already imported as pd and np"
            )

        elif isinstance(node, ast.Call):
            func_name = _get_call_name(node)
            if func_name in FORBIDDEN_CALLS:
                violations.append(f"Forbidden call: '{func_name}()'")

        elif isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in FORBIDDEN_MODULES:
                violations.append(
                    f"Forbidden module access: '{node.value.id}.{node.attr}'"
                )

    if extra_checks:
        for check in extra_checks:
            violations.extend(check(tree))

    return violations


def build_restricted_namespace(**extra_vars: Any) -> dict[str, Any]:
    """Build a restricted execution namespace with pd, np, and safe builtins.

    Any *extra_vars* are injected as additional top-level names
    (e.g. input DataFrames for analysis code).
    """
    restricted_builtins = {
        name: getattr(builtins, name)
        for name in ALLOWED_BUILTINS
        if hasattr(builtins, name)
    }

    namespace: dict[str, Any] = {
        "pd": pd,
        "np": np,
        "__builtins__": restricted_builtins,
    }
    namespace.update(extra_vars)
    return namespace


def execute_in_sandbox(code: str, namespace: dict[str, Any]) -> dict[str, Any]:
    """``exec()`` *code* in the given namespace and return it.

    The caller is responsible for building the namespace via
    ``build_restricted_namespace`` and extracting outputs afterward.
    """
    exec(code, namespace)  # noqa: S102
    return namespace
