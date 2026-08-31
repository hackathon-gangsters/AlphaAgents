"""Backend-neutral helpers for directly invoked typed workflow agents.

The Analyst Team uses :class:`TeamSpec` through ``workflow.team``. Research and
Validation invoke individual agents so each typed response has its own parse and
repair budget. Both paths select the concrete SDK through ``get_backend()``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from agent_runtime.workflow import trace_client
from agent_runtime.workflow.backends import (
    DirectAgentSpec,
    ReasoningEffort,
    get_backend,
)
from agent_runtime.workflow.backends.base import AgentConfigurationError

ResponseModelT = TypeVar("ResponseModelT", bound=BaseModel)


class AgentResponseValidationError(ValueError):
    """Raised when an agent exhausts its typed-response repair budget."""

    def __init__(self, attempts: int, errors: str) -> None:
        super().__init__(
            f"agent response was invalid after {attempts} attempt(s): {errors}"
        )
        self.attempts = attempts
        self.errors = errors


class AgentInvocationError(RuntimeError):
    """Raised when an agent invocation exhausts its transient retry budget."""

    def __init__(self, attempts: int, errors: str) -> None:
        super().__init__(
            f"agent invocation failed after {attempts} attempt(s): {errors}"
        )
        self.attempts = attempts
        self.errors = errors


def build_direct_agent_config(
    instructions: str,
    *,
    custom_tools: Sequence[Callable[..., Any]] = (),
    response_model: type[BaseModel] | None = None,
    reasoning_effort: ReasoningEffort | None = None,
) -> DirectAgentSpec:
    """Build the neutral specification for one directly invoked agent."""
    return DirectAgentSpec(
        instructions=instructions,
        custom_tools=tuple(custom_tools),
        response_model=response_model,
        reasoning_effort=reasoning_effort,
    )


async def run_agent(config: DirectAgentSpec, prompt: str) -> str:
    """Run one direct agent through the selected backend."""
    return await get_backend().run_direct(config, prompt)


def _extract_json_objects(text: str) -> list[str]:
    """Return balanced top-level ``{...}`` objects found in text.

    Tolerates prose around JSON while scanning brace depth and skipping over
    string contents. Multiple objects are retained so a schema preceding the
    actual response does not mask the response.
    """
    objects: list[str] = []
    start: int | None = None
    depth = 0
    in_string = False
    escape = False
    for i, ch in enumerate(text):
        if depth == 0 and ch != "{":
            continue
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                objects.append(text[start : i + 1])
                start = None
    return objects


def parse_agent_response(
    raw_response: str, response_model: type[ResponseModelT]
) -> ResponseModelT:
    """Parse one captured final response as a Pydantic model.

    Accept harmless wrappers or prose and prefer the last valid top-level JSON
    object, since some providers prepend the response schema.
    """
    normalized = raw_response.strip()
    if normalized.startswith("<answer>"):
        normalized = normalized.removeprefix("<answer>").lstrip()
    if normalized.endswith("</answer>"):
        normalized = normalized.removesuffix("</answer>").rstrip()
    try:
        return response_model.model_validate_json(normalized)
    except (ValidationError, ValueError) as exact_error:
        for candidate in reversed(_extract_json_objects(normalized)):
            try:
                return response_model.model_validate_json(candidate)
            except (ValidationError, ValueError):
                continue
        raise exact_error


async def run_agent_with_response_model(
    config: DirectAgentSpec,
    prompt: str,
    response_model: type[ResponseModelT],
    *,
    max_repairs: int = 1,
    response_validator: Callable[[ResponseModelT], ResponseModelT] | None = None,
) -> ResponseModelT:
    """Capture, validate, and repair one agent's JSON final response."""
    if max_repairs < 0:
        raise ValueError("max_repairs must be non-negative")

    attempt_prompt = prompt
    last_error = ""
    last_failure_kind = "response"
    raw_response = ""
    for attempt in range(max_repairs + 1):
        try:
            with trace_client.attempt_scope(attempt + 1):
                raw_response = await run_agent(config, attempt_prompt)
        except AgentConfigurationError:
            raise
        except Exception as exc:  # noqa: BLE001 - an agent invocation boundary.
            last_error = f"{type(exc).__name__}: {exc}"
            last_failure_kind = "invocation"
            if attempt == max_repairs:
                break
            attempt_prompt = (
                f"{prompt}\n\nThe previous attempt failed before producing a "
                "valid response. Return a complete JSON object only that conforms "
                f"to the requested schema. Failure:\n{last_error}"
            )
            continue

        try:
            parsed = parse_agent_response(raw_response, response_model)
            return response_validator(parsed) if response_validator else parsed
        except (ValidationError, ValueError) as exc:
            last_error = str(exc)
            last_failure_kind = "response"
            if attempt == max_repairs:
                break
            attempt_prompt = (
                f"{prompt}\n\nYour previous final response was invalid:\n"
                f"{raw_response}\n\nReturn a complete JSON object only that conforms "
                f"to the requested schema. Validation errors:\n{last_error}"
            )

    if last_failure_kind == "invocation":
        raise AgentInvocationError(max_repairs + 1, last_error)
    raise AgentResponseValidationError(max_repairs + 1, last_error)
