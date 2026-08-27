"""Restricted execution for frozen, parameterized signal functions.

This is a deliberately narrow code boundary, not a general Python runtime.
Static checks reject common escape hatches and obvious look-ahead operations;
execution runs in a child process with a bounded wall-clock lifetime.  The
workflow container remains the outer resource boundary.
"""

from __future__ import annotations

import ast
import builtins
import multiprocessing as mp
import queue
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from agent_runtime.backtest.models import Signal

SIGNAL_FUNCTION_NAME = "generate_signals"
VALID_SIGNALS = frozenset(signal.value for signal in Signal)
_FORBIDDEN_CALLS = frozenset(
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
        "globals",
        "locals",
        "vars",
        "help",
    }
)
_FORBIDDEN_MODULES = frozenset(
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
        "multiprocessing",
    }
)
_ALLOWED_BUILTINS = {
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
    "ValueError",
    "TypeError",
    "KeyError",
    "IndexError",
    "ZeroDivisionError",
}


class StrategyValidationError(ValueError):
    """Raised when a frozen strategy violates the supported contract."""


class StrategyExecutionError(RuntimeError):
    """Raised when a strategy cannot safely produce a usable signal series."""


def validate_code(code: str) -> list[str]:
    """Return static contract and safety violations; an empty list is valid."""
    if not isinstance(code, str) or not code.strip():
        return ["Strategy source code must be a non-empty string."]
    if len(code.encode("utf-8")) > 100_000:
        return ["Strategy source code exceeds the 100 KiB limit."]
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"Syntax error: {exc}"]

    violations: list[str] = []
    functions = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name == SIGNAL_FUNCTION_NAME
    ]
    if len(functions) != 1:
        violations.append(
            f"Define exactly one top-level '{SIGNAL_FUNCTION_NAME}(data, parameters)' function."
        )
    elif isinstance(functions[0], ast.AsyncFunctionDef):
        violations.append(f"'{SIGNAL_FUNCTION_NAME}' must not be async.")
    else:
        _validate_signal_signature(functions[0], violations)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            violations.append(
                "Imports are not allowed; pandas and NumPy are preloaded."
            )
        elif isinstance(node, ast.Call):
            name = _call_name(node)
            if name in _FORBIDDEN_CALLS:
                violations.append(f"Forbidden call: '{name}()'.")
            if _is_negative_shift(node):
                violations.append(
                    "Negative shift is future-looking and is not allowed."
                )
            if _is_centered_rolling(node):
                violations.append(
                    "Centered rolling windows are future-looking and are not allowed."
                )
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                violations.append("Dunder attribute access is not allowed.")
            if isinstance(node.value, ast.Name) and node.value.id in _FORBIDDEN_MODULES:
                violations.append(
                    f"Forbidden module access: '{node.value.id}.{node.attr}'."
                )
        elif isinstance(node, ast.Name) and node.id.startswith("__"):
            violations.append("Dunder names are not allowed.")
        elif _is_negative_iloc(node):
            violations.append(
                "Negative iloc indexing can observe future data and is not allowed."
            )

    return _unique(violations)


def execute_signal_function(
    code: str,
    data: pd.DataFrame,
    parameters: Mapping[str, str | bool | int | float],
    *,
    timeout_seconds: float = 2.0,
    memory_limit_mb: int = 512,
    verify_prefix_invariance: bool = True,
    max_rows: int = 10_000,
) -> pd.Series:
    """Execute a validated ``generate_signals(data, parameters)`` function.

    Boolean output is accepted as a convenient long-only contract: ``True`` is
    ``BUY`` and ``False`` is ``SELL``.  String output must use the ``Signal``
    enum values.  Prefix invariance is checked in the same timed child process,
    so a signal at date *t* cannot depend on rows after *t*.
    """
    violations = validate_code(code)
    if violations:
        raise StrategyValidationError(" ".join(violations))
    if not isinstance(data, pd.DataFrame):
        raise TypeError("Strategy data must be a pandas DataFrame.")
    if len(data) > max_rows:
        raise StrategyExecutionError(
            f"Strategy input exceeds the {max_rows}-row limit."
        )
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if memory_limit_mb <= 0:
        raise ValueError("memory_limit_mb must be positive")

    context = _multiprocessing_context()
    result_queue: mp.Queue[Any] = context.Queue(maxsize=1)
    process = context.Process(
        target=_execute_worker,
        args=(
            code,
            data.copy(),
            dict(parameters),
            memory_limit_mb,
            verify_prefix_invariance,
            result_queue,
        ),
    )
    process.start()
    process.join(timeout_seconds)
    if process.is_alive():
        process.terminate()
        process.join()
        raise StrategyExecutionError(
            f"Strategy execution exceeded the {timeout_seconds:g}-second limit."
        )
    try:
        status, payload = result_queue.get_nowait()
    except queue.Empty as exc:
        raise StrategyExecutionError(
            "Strategy execution ended without a result (possibly resource constrained)."
        ) from exc
    finally:
        result_queue.close()
        result_queue.join_thread()
    if status != "ok":
        raise StrategyExecutionError(str(payload))
    return pd.Series(payload, index=data.index, dtype="object")


def _execute_worker(
    code: str,
    data: pd.DataFrame,
    parameters: dict[str, str | bool | int | float],
    memory_limit_mb: int,
    verify_prefix_invariance: bool,
    result_queue: mp.Queue[Any],
) -> None:
    try:
        _apply_memory_limit(memory_limit_mb)
        namespace = build_restricted_namespace()
        exec(code, namespace)  # noqa: S102 - namespace is deliberately restricted.
        fn = namespace[SIGNAL_FUNCTION_NAME]
        signals = _coerce_signals(fn(data.copy(), parameters), len(data))
        if verify_prefix_invariance:
            for row_count in range(1, len(data) + 1):
                prefix = data.iloc[:row_count].copy()
                prefix_signals = _coerce_signals(fn(prefix, parameters), row_count)
                if prefix_signals.iloc[-1] != signals.iloc[row_count - 1]:
                    raise StrategyExecutionError(
                        "Strategy is not prefix-invariant at row "
                        f"{row_count - 1}; it appears to observe future rows."
                    )
        result_queue.put(("ok", signals.tolist()))
    except Exception as exc:  # noqa: BLE001 - process boundary serializes failures.
        result_queue.put(("error", f"Strategy execution failed: {exc}"))


def build_restricted_namespace() -> dict[str, Any]:
    """Provide only pandas, NumPy, and a small allowlist of builtins."""
    safe_builtins = {
        name: getattr(builtins, name)
        for name in _ALLOWED_BUILTINS
        if hasattr(builtins, name)
    }
    return {"pd": pd, "np": np, "__builtins__": safe_builtins}


def _coerce_signals(result: object, expected_length: int) -> pd.Series:
    if not isinstance(result, pd.Series):
        raise TypeError(
            "generate_signals must return a pandas Series, got "
            f"{type(result).__name__}."
        )
    if len(result) != expected_length:
        raise ValueError(
            f"Signal output length {len(result)} does not match input length {expected_length}."
        )
    if pd.api.types.is_bool_dtype(result):
        return result.map({True: Signal.BUY.value, False: Signal.SELL.value})
    normalized = result.astype("object").map(lambda value: str(value).upper())
    invalid = sorted(set(normalized.unique()) - VALID_SIGNALS)
    if invalid:
        raise ValueError("Invalid signal values: " + ", ".join(invalid))
    return normalized


def _validate_signal_signature(node: ast.FunctionDef, violations: list[str]) -> None:
    args = node.args
    names = [argument.arg for argument in args.posonlyargs + args.args]
    if (
        names != ["data", "parameters"]
        or args.vararg is not None
        or args.kwarg is not None
        or args.kwonlyargs
        or args.defaults
        or args.kw_defaults
    ):
        violations.append(
            "generate_signals must have exactly the signature "
            "generate_signals(data, parameters)."
        )


def _call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _is_negative_shift(node: ast.Call) -> bool:
    if not isinstance(node.func, ast.Attribute) or node.func.attr != "shift":
        return False
    candidate = (
        node.args[0]
        if node.args
        else next(
            (keyword.value for keyword in node.keywords if keyword.arg == "periods"),
            None,
        )
    )
    return _negative_number(candidate)


def _is_centered_rolling(node: ast.Call) -> bool:
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "rolling"
        and any(
            keyword.arg == "center"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in node.keywords
        )
    )


def _is_negative_iloc(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == "iloc"
        and _negative_number(node.slice)
    )


def _negative_number(node: ast.AST | None) -> bool:
    return (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, int | float)
        and node.operand.value > 0
    )


def _multiprocessing_context() -> mp.context.BaseContext:
    # Fork avoids re-importing an application module for every symbol on Unix;
    # Windows does not offer it, so use the portable fallback there.
    try:
        return mp.get_context("fork")
    except ValueError:
        return mp.get_context("spawn")


def _apply_memory_limit(memory_limit_mb: int) -> None:
    """Apply an address-space cap when the host OS exposes one.

    The outer workflow container remains the definitive memory boundary.  This
    narrower limit protects normal Unix worker processes without making the
    sandbox unavailable on platforms that do not implement ``resource``.
    """
    try:
        import resource

        limit = memory_limit_mb * 1024 * 1024
        current_soft, current_hard = resource.getrlimit(resource.RLIMIT_AS)
        hard_limit = (
            limit
            if current_hard == resource.RLIM_INFINITY
            else min(limit, current_hard)
        )
        soft_limit = (
            limit
            if current_soft == resource.RLIM_INFINITY
            else min(limit, current_soft)
        )
        resource.setrlimit(resource.RLIMIT_AS, (soft_limit, hard_limit))
    except (ImportError, OSError, ValueError):
        # Windows and some managed runtimes do not expose this resource limit.
        return


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))
