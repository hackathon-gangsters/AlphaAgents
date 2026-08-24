"""Strategy code generation via K2 Think API with self-healing retry loop.

generate_strategy_code() takes an LLM instance (from the orchestrator),
generates a signal function, validates it, dry-runs it, and retries on failure.
"""

from __future__ import annotations

import logging
import re
import traceback

import numpy as np
import pandas as pd
from langchain_core.messages import HumanMessage, SystemMessage

from alpha_agents.agent.prompts import CODE_GEN_PROMPT
from alpha_agents.backtest.sandbox import execute_signal_function, validate_code

logger = logging.getLogger(__name__)

MAX_RETRIES = 3


def generate_strategy_code(
    llm: object,
    entry_rule: str,
    exit_rule: str,
    sample_data: pd.DataFrame | None = None,
) -> str:
    """Generate a signal function with self-healing retry loop.

    Args:
        llm: A ChatOpenAI (or compatible) instance from the orchestrator.
        entry_rule: Natural language entry rule.
        exit_rule: Natural language exit rule.
        sample_data: Optional small DataFrame for dry-run validation.
            If not provided, a synthetic 100-row sample is used.

    Returns:
        Validated Python code string containing generate_signals().

    Raises:
        ValueError: If all retry attempts fail.
    """
    if sample_data is None:
        sample_data = _synthetic_sample()

    base_prompt = CODE_GEN_PROMPT.format(entry_rule=entry_rule, exit_rule=exit_rule)
    errors_context = ""

    for attempt in range(1, MAX_RETRIES + 1):
        prompt = base_prompt
        if errors_context:
            prompt += (
                f"\n\nYour previous attempt had errors. Fix them:\n{errors_context}"
            )

        response = llm.invoke(
            [
                SystemMessage(content=prompt),
                HumanMessage(content=f"Entry: {entry_rule}\nExit: {exit_rule}"),
            ]
        )

        code = extract_code(str(response.content))
        logger.info(
            "Code gen attempt %d/%d, code length: %d", attempt, MAX_RETRIES, len(code)
        )

        violations = validate_code(code)
        if violations:
            errors_context = "AST validation errors:\n" + "\n".join(
                f"- {v}" for v in violations
            )
            logger.warning("Attempt %d failed AST validation: %s", attempt, violations)
            continue

        try:
            execute_signal_function(code, sample_data)
        except Exception as e:
            errors_context = f"Runtime error:\n{traceback.format_exc()}"
            logger.warning("Attempt %d failed dry-run: %s", attempt, e)
            continue

        logger.info("Code gen succeeded on attempt %d", attempt)
        return code

    raise ValueError(
        f"Code generation failed after {MAX_RETRIES} attempts. Last error:\n{errors_context}"
    )


def extract_code(raw: str) -> str:
    """Strip markdown fences and thinking tags, return the Python function."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    if "</think>" in cleaned:
        cleaned = re.sub(r"^.*?</think>\s*", "", cleaned, flags=re.DOTALL)

    fence_match = re.search(r"```(?:python)?\s*\n(.*?)```", cleaned, re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()

    if "def generate_signals" in cleaned:
        start = cleaned.index("def generate_signals")
        return cleaned[start:].strip()

    return cleaned.strip()


def _synthetic_sample(n_rows: int = 100) -> pd.DataFrame:
    """Generate a small synthetic OHLCV DataFrame for dry-run validation."""
    rng = np.random.default_rng(42)
    dates = pd.bdate_range("2020-01-01", periods=n_rows)
    close = 100.0 + np.cumsum(rng.normal(0, 1, n_rows))
    return pd.DataFrame(
        {
            "date": [d.strftime("%Y-%m-%d") for d in dates],
            "open": close + rng.normal(0, 0.5, n_rows),
            "high": close + abs(rng.normal(0, 1, n_rows)),
            "low": close - abs(rng.normal(0, 1, n_rows)),
            "close": close + rng.normal(0, 0.3, n_rows),
            "adj_close": close,
            "volume": rng.integers(100_000, 10_000_000, n_rows).astype(float),
        }
    )
