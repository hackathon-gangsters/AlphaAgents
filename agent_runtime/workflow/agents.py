"""Declarative agent wrapper for the Google Antigravity SDK.

Define a subagent once as a ``SubagentSpec``; ``build_team_config`` assembles the
orchestrator ``LocalAgentConfig`` (deriving ``allowed_subagents`` from the specs
so names never desync), and ``run_agent`` wraps the ``Agent`` lifecycle.

Adding a subagent = one ``SubagentSpec``.  Adding a new agent/team = new
orchestrator instructions + ``build_team_config(...)`` + ``run_agent(...)``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import wraps
from inspect import iscoroutinefunction, signature
from typing import Any, TypeVar, get_type_hints

from google.antigravity import Agent, LocalAgentConfig, types
from google.antigravity.tools.tool_runner import ToolWithSchema
from pydantic import BaseModel, TypeAdapter, ValidationError

from agent_runtime import config
from agent_runtime.config import SKILLS_DIR
from agent_runtime.models import TraceEvent
from agent_runtime.workflow import trace_client


def _model_backend_kwargs() -> dict[str, Any]:
    """Model-backend kwargs for ``LocalAgentConfig``.

    When Vertex AI is enabled (``USE_VERTEX``), route the SDK through the Vertex
    backend (Standard mode) using the configured project/location; auth then
    flows through Application Default Credentials. Otherwise return ``{}`` so the
    SDK falls back to its default Gemini Developer API (``GEMINI_API_KEY``).
    """
    if not config.USE_VERTEX:
        return {}
    return {
        "vertex": True,
        "project": config.GCP_PROJECT,
        "location": config.GCP_LOCATION,
    }


# Reusable tool presets.
WEB_TOOLS: tuple[types.BuiltinTools, ...] = (
    types.BuiltinTools.SEARCH_WEB,
    types.BuiltinTools.READ_URL_CONTENT,
)

ResponseModelT = TypeVar("ResponseModelT", bound=BaseModel)


class AgentResponseValidationError(ValueError):
    """Raised when an agent exhausts its typed-response repair budget."""

    def __init__(self, attempts: int, errors: str) -> None:
        super().__init__(
            f"agent response was invalid after {attempts} attempt(s): {errors}"
        )
        self.attempts = attempts
        self.errors = errors


def copy_safe_custom_tool(tool: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a stateful tool so agent-config deep copies retain its owner.

    The Antigravity ``Agent`` deep-copies its configuration.  A bound method
    would deep-copy its owner, which fails for owners containing synchronization
    primitives and would detach job-local state even if copying succeeded.
    Functions are atomic under ``copy.deepcopy``; this closure therefore keeps
    the original callable and its owner shared with the orchestrator.
    """
    if iscoroutinefunction(tool):

        @wraps(tool)
        async def async_tool(*args: Any, **kwargs: Any) -> Any:
            return await tool(*args, **kwargs)

        _resolve_tool_annotations(async_tool, tool)
        return _tool_with_schema(async_tool)

    @wraps(tool)
    def sync_tool(*args: Any, **kwargs: Any) -> Any:
        return tool(*args, **kwargs)

    _resolve_tool_annotations(sync_tool, tool)
    return _tool_with_schema(sync_tool)


def _resolve_tool_annotations(
    wrapper: Callable[..., Any], tool: Callable[..., Any]
) -> None:
    """Attach source-module annotations for SDK function-schema generation."""
    try:
        resolved_hints = get_type_hints(tool)
    except (NameError, TypeError):
        return

    original_signature = signature(tool)
    wrapper.__annotations__ = resolved_hints
    wrapper.__signature__ = original_signature.replace(
        parameters=[
            parameter.replace(annotation=resolved_hints.get(name, parameter.annotation))
            for name, parameter in original_signature.parameters.items()
        ],
        return_annotation=resolved_hints.get(
            "return", original_signature.return_annotation
        ),
    )


def _tool_with_schema(tool: Callable[..., Any]) -> ToolWithSchema:
    """Attach an explicit JSON Schema instead of SDK callable inference."""
    tool_signature = signature(tool)
    hints = get_type_hints(tool)
    properties: dict[str, object] = {}
    required: list[str] = []
    definitions: dict[str, object] = {}
    for name, parameter in tool_signature.parameters.items():
        if parameter.kind.name in {"VAR_POSITIONAL", "VAR_KEYWORD"}:
            continue
        annotation = hints.get(name, parameter.annotation)
        parameter_schema = TypeAdapter(annotation).json_schema()
        definitions.update(parameter_schema.pop("$defs", {}))
        properties[name] = parameter_schema
        if parameter.default is parameter.empty:
            required.append(name)

    schema: dict[str, object] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    if definitions:
        schema["$defs"] = definitions
    tool_with_schema = ToolWithSchema(tool, schema)
    tool_with_schema.__signature__ = tool_signature
    tool_with_schema.__annotations__ = tool.__annotations__
    return tool_with_schema


@dataclass(frozen=True)
class SubagentSpec:
    """One declarative subagent. Defaults to the built-in web tools."""

    name: str
    description: str
    instructions: str
    tools: Sequence[types.BuiltinTools] = field(
        default_factory=lambda: tuple(WEB_TOOLS)
    )
    custom_tools: Sequence[Callable[..., Any]] = field(default_factory=tuple)

    def to_config(self) -> types.SubagentConfig:
        return types.SubagentConfig(
            name=self.name,
            description=self.description,
            system_instructions=self.instructions,
            capabilities=types.SubagentCapabilities(enabled_tools=list(self.tools)),
            tools=list(self.custom_tools),
        )


def build_team_config(
    orchestrator_instructions: str,
    subagents: Sequence[SubagentSpec],
    skills_paths: list[str] | None = None,
    hooks: list[Any] | None = None,
    enabled_tools: Sequence[types.BuiltinTools] | None = None,
) -> LocalAgentConfig:
    """Assemble an orchestrator config from subagent specs"""
    return LocalAgentConfig(
        system_instructions=orchestrator_instructions,
        subagents=[spec.to_config() for spec in subagents],
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            allowed_subagents=[spec.name for spec in subagents],
            enabled_tools=list(enabled_tools) if enabled_tools is not None else None,
        ),
        skills_paths=skills_paths if skills_paths is not None else [SKILLS_DIR],
        hooks=hooks,
    )


def build_direct_agent_config(
    instructions: str,
    *,
    custom_tools: Sequence[Callable[..., Any]] = (),
    response_model: type[BaseModel] | None = None,
    hooks: list[Any] | None = None,
) -> LocalAgentConfig:
    """Build one directly invoked agent with no built-in tools or subagents.

    Validation reviews need a final response that can be attributed to one
    investigator and retried independently.  Running that investigator
    directly, rather than asking a parent agent to delegate and then trying to
    recover a named child response from a transcript, provides that boundary.
    """
    return LocalAgentConfig(
        system_instructions=instructions,
        capabilities=types.CapabilitiesConfig(
            enable_subagents=False,
            enabled_tools=[],
        ),
        tools=list(custom_tools),
        response_schema=response_model,
        skills_paths=[],
        hooks=hooks,
        **_model_backend_kwargs(),
    )


async def run_agent(config: LocalAgentConfig, prompt: str) -> str:
    """Run an agent, streaming thought/text tokens as trace events"""
    parts: list[str] = []
    async with Agent(config) as agent:
        response = await agent.chat(prompt)
        async for chunk in response.chunks:
            if isinstance(chunk, types.Thought):
                await trace_client.emit(TraceEvent(kind="thought", text=chunk.text))
            elif isinstance(chunk, types.Text):
                await trace_client.emit(TraceEvent(kind="text", text=chunk.text))
                parts.append(chunk.text)
    return "".join(parts)


def parse_agent_response(
    raw_response: str, response_model: type[ResponseModelT]
) -> ResponseModelT:
    """Parse one captured final response as a Pydantic model.

    Investigator prompts will request JSON-only output.  Keeping parsing at
    this boundary makes malformed final responses retryable without rerunning
    deterministic experiment work.
    """
    return response_model.model_validate_json(raw_response)


async def run_agent_with_response_model(
    config: LocalAgentConfig,
    prompt: str,
    response_model: type[ResponseModelT],
    *,
    max_repairs: int = 1,
    response_validator: Callable[[ResponseModelT], ResponseModelT] | None = None,
) -> ResponseModelT:
    """Capture, validate, and repair one agent's JSON final response.

    This deliberately runs the target agent directly rather than trying to
    infer a named subagent's final response from an orchestrator transcript.
    The SDK exposes per-trajectory IDs but not a stable subagent-name-to-final-
    response mapping, so direct invocation gives every investigator an exact
    response, its own parse result, and its own repair budget.  A caller may
    also supply a result-dependent validator, such as validation of evidence
    paths against the completed experiment.  Those failures share the same
    repair budget as schema failures.
    """
    if max_repairs < 0:
        raise ValueError("max_repairs must be non-negative")

    attempt_prompt = prompt
    last_error = ""
    raw_response = ""
    for attempt in range(max_repairs + 1):
        try:
            raw_response = await run_agent(config, attempt_prompt)
            parsed = parse_agent_response(raw_response, response_model)
            return response_validator(parsed) if response_validator else parsed
        except (ValidationError, ValueError) as exc:
            last_error = str(exc)
            if attempt == max_repairs:
                break
            attempt_prompt = (
                f"{prompt}\n\nYour previous final response was invalid:\n"
                f"{raw_response}\n\nReturn a complete JSON object only that conforms "
                f"to the requested schema. Validation errors:\n{last_error}"
            )
        except Exception as exc:  # noqa: BLE001 - an agent invocation boundary.
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt == max_repairs:
                break
            attempt_prompt = (
                f"{prompt}\n\nThe previous attempt failed before producing a "
                "valid response. Return a complete JSON object only that conforms "
                f"to the requested schema. Failure:\n{last_error}"
            )

    raise AgentResponseValidationError(max_repairs + 1, last_error)
