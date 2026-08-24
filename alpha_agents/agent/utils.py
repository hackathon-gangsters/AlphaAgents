from __future__ import annotations

import ast
import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncGenerator
from typing import Any

from pydantic import BaseModel

from alpha_agents.agent.constants import (
    K2_RPM_MAX_RETRIES,
    K2_RPM_WAIT_SECONDS,
)
from alpha_agents.api.schemas import ArtifactData, ArtifactType
from alpha_agents.tools import ALL_TOOLS

TOOL_MAP = {t.name: t for t in ALL_TOOLS}

# K2 sometimes refers to tools by positional name (func0, func1, func2)
_FUNC_INDEX_MAP = {f"func{i}": t.name for i, t in enumerate(ALL_TOOLS)}

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)
_PARTIAL_THINK_RE = re.compile(r"^.*?</think>\s*", re.DOTALL)
_FN_CALL_RE = re.compile(r"FN_CALL\s*=\s*True\s*\n\s*(\w+)\s*\(", re.MULTILINE)

logger = logging.getLogger(__name__)


def build_openai_tool_schemas() -> list[dict]:
    """Convert LangChain @tool definitions to OpenAI function-calling format."""
    schemas = []
    for t in ALL_TOOLS:
        input_schema = t.get_input_schema().model_json_schema()
        input_schema.pop("title", None)
        input_schema.pop("description", None)
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": input_schema,
                },
            }
        )
    return schemas


TOOL_SCHEMAS = build_openai_tool_schemas()

TOOL_STEP_LABELS = {
    "get_available_filters": "Discover Available Filters",
    "get_symbols": "Resolve Matching Symbols",
    "get_price_summary": "Retrieve Price Summary",
    "run_backtest": "Run Backtest",
    "get_schema": "Inspect Analysis Store",
    "execute_python_code": "Run Analysis Code",
    "plot": "Create Visualization",
}


def get_tool_step_label(tool_name: str) -> str:
    """Return a human-readable timeline label for a tool name."""
    return TOOL_STEP_LABELS.get(tool_name, "Execute Tool Step")


def strip_think_tags(text: str) -> str:
    text = _THINK_RE.sub("", text)
    if "</think>" in text:
        text = _PARTIAL_THINK_RE.sub("", text)
    return text.strip()


def parse_fn_call(
    text: str, valid_names: set[str] | None = None
) -> tuple[str, dict] | None:
    """Parse K2's text-based FN_CALL=True format.

    If *valid_names* is provided, tool names are checked against it
    instead of the global ``TOOL_MAP``.
    """
    cleaned = strip_think_tags(text)
    match = _FN_CALL_RE.search(cleaned)
    if not match:
        return None

    raw_name = match.group(1)
    resolved_name = _FUNC_INDEX_MAP.get(raw_name, raw_name)
    allowed = valid_names if valid_names is not None else set(TOOL_MAP.keys())
    if resolved_name not in allowed:
        return None

    call_start = cleaned.index(raw_name, match.start())
    call_str = cleaned[call_start:]

    paren_depth = 0
    end = None
    for i, ch in enumerate(call_str):
        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth -= 1
            if paren_depth == 0:
                end = i + 1
                break
    if end is None:
        return None

    call_str = call_str[:end]
    try:
        tree = ast.parse(call_str, mode="eval")
        call_node = tree.body
        kwargs = {kw.arg: ast.literal_eval(kw.value) for kw in call_node.keywords}
        return resolved_name, kwargs
    except (SyntaxError, ValueError):
        return None


def build_artifact_from_json(
    result: str,
    artifact_type: ArtifactType,
    model: type[BaseModel] | None = None,
    defaults: dict[str, Any] | None = None,
    exclude_keys: set[str] | None = None,
) -> ArtifactData | None:
    """Parse a JSON tool result into a validated ArtifactData."""
    try:
        parsed = json.loads(result)
        if not isinstance(parsed, dict):
            return None
        if defaults:
            parsed = {**defaults, **parsed}
        if model:
            validated = model.model_validate(parsed)
            parsed = validated.model_dump()
        if exclude_keys:
            for key in exclude_keys:
                parsed.pop(key, None)
        return ArtifactData(type=artifact_type, payload=parsed)
    except (json.JSONDecodeError, Exception):
        return None


def extract_narrative(text: str) -> str:
    """Extract the message field from a JSON response, or return text as-is."""
    json_match = re.search(r"\{[\s\S]*\}", text)
    if json_match:
        try:
            data = json.loads(json_match.group())
            if "message" in data:
                return data["message"]
        except (json.JSONDecodeError, Exception):
            pass
    return text


def parse_intent_response(response) -> ArtifactType:
    """Parse the intent classification from an LLM response."""
    raw = strip_think_tags(str(response.content))
    cleaned = raw.strip().lower().strip('"').strip("'")
    logger.info("Intent classification: %s", cleaned)
    return ArtifactType(cleaned)


def summarize_tool_result(tool_name: str, result: str) -> str:
    """Produce a compact summary of a tool result for timeline display."""
    if tool_name == "get_price_summary":
        try:
            parsed = json.loads(result)
            summary = {
                "metricsCount": len(parsed.get("metrics", [])),
                "pricePoints": len(parsed.get("priceTrend", [])),
                "topMovers": len(parsed.get("topMovers", [])),
            }
            return json.dumps(summary, ensure_ascii=True)
        except (json.JSONDecodeError, AttributeError):
            pass
    elif tool_name == "run_backtest":
        try:
            parsed = json.loads(result)
            if isinstance(parsed, dict):
                return json.dumps(compact_backtest_context(parsed), ensure_ascii=True)
        except (json.JSONDecodeError, AttributeError):
            pass
    elif tool_name == "plan_strategy":
        try:
            parsed = json.loads(result)
            if isinstance(parsed, dict):
                return json.dumps(compact_strategy_context(parsed), ensure_ascii=True)
        except (json.JSONDecodeError, AttributeError):
            pass
    return result if len(result) <= 800 else f"{result[:800]}... [truncated]"


def compact_backtest_context(payload: dict) -> dict:
    """Reduce a run_backtest payload to LLM-friendly size for conversation history."""
    return {
        "metrics": payload.get("metrics", []),
        "tradeCount": len(payload.get("trades", [])),
        "equityCurvePoints": len(payload.get("equityCurve", [])),
        "strategyConfig": payload.get("strategyConfig", {}),
        "explanation": payload.get("explanation", []),
    }


def compact_strategy_context(payload: dict) -> dict:
    """Reduce a plan_strategy payload to LLM-friendly size for conversation history."""
    code = payload.get("generatedCode", "")
    first_line = code.split("\n", 1)[0] if code else ""
    return {
        "status": payload.get("status", ""),
        "config": payload.get("config", {}),
        "preview": payload.get("preview", ""),
        "codePreview": first_line,
    }


def execute_tool(name: str, args: dict) -> str:
    tool = TOOL_MAP[name]
    try:
        result = tool.invoke(args)
        return result if isinstance(result, str) else json.dumps(result)
    except Exception as e:
        logger.warning("Tool %s raised %s: %s", name, type(e).__name__, e)
        return json.dumps({"error": f"{type(e).__name__}: {e}"})


_RETRYABLE_SUBSTRINGS = (
    "busy",
    "remoteprotocolerror",
    "incomplete chunked",
    "connection reset",
)


def _is_retryable(exc: Exception) -> bool:
    """Return True if the exception is transient and worth retrying."""
    if isinstance(exc, (ConnectionError | OSError)):
        return True
    msg = str(exc).lower()
    return any(s in msg for s in _RETRYABLE_SUBSTRINGS)


def invoke_with_rate_limit(llm, messages, **kwargs):
    """Invoke the LLM with retry on transient errors."""
    for attempt in range(K2_RPM_MAX_RETRIES):
        try:
            response = llm.invoke(messages, **kwargs)
            return response
        except Exception as e:
            if _is_retryable(e) and attempt < K2_RPM_MAX_RETRIES - 1:
                logger.info(
                    "K2 transient error, waiting %ds (attempt %d/%d): %s",
                    K2_RPM_WAIT_SECONDS,
                    attempt + 1,
                    K2_RPM_MAX_RETRIES,
                    type(e).__name__,
                )
                time.sleep(K2_RPM_WAIT_SECONDS)
            else:
                raise


async def ainvoke_with_rate_limit(llm, messages, **kwargs):
    """Async invoke the LLM with retry on transient errors."""
    for attempt in range(K2_RPM_MAX_RETRIES):
        try:
            return await llm.ainvoke(messages, **kwargs)
        except Exception as e:
            if _is_retryable(e) and attempt < K2_RPM_MAX_RETRIES - 1:
                logger.info(
                    "K2 transient error (async), waiting %ds (attempt %d/%d): %s",
                    K2_RPM_WAIT_SECONDS,
                    attempt + 1,
                    K2_RPM_MAX_RETRIES,
                    type(e).__name__,
                )
                await asyncio.sleep(K2_RPM_WAIT_SECONDS)
            else:
                raise


async def astream_with_rate_limit(llm, messages, **kwargs) -> AsyncGenerator:
    """Async-stream LLM tokens with retry on transient errors.

    Only retries if the error occurs before any chunks have been yielded.
    Mid-stream failures are re-raised since the caller already has partial data.
    """
    for attempt in range(K2_RPM_MAX_RETRIES):
        yielded_any = False
        try:
            async for chunk in llm.astream(messages, **kwargs):
                yielded_any = True
                yield chunk
            return
        except Exception as e:
            if yielded_any:
                raise
            if _is_retryable(e) and attempt < K2_RPM_MAX_RETRIES - 1:
                logger.info(
                    "K2 transient error (stream), waiting %ds (attempt %d/%d): %s",
                    K2_RPM_WAIT_SECONDS,
                    attempt + 1,
                    K2_RPM_MAX_RETRIES,
                    type(e).__name__,
                )
                await asyncio.sleep(K2_RPM_WAIT_SECONDS)
            else:
                raise
