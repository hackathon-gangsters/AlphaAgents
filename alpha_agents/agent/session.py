"""Chat session state and history management."""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from alpha_agents.agent.constants import RECENT_MESSAGES_KEEP, SUMMARIZE_THRESHOLD
from alpha_agents.agent.models import SessionState
from alpha_agents.agent.prompts import SUMMARIZE_PROMPT
from alpha_agents.agent.utils import invoke_with_rate_limit, strip_think_tags
from alpha_agents.api.schemas import ArtifactData, ArtifactType

logger = logging.getLogger(__name__)


class Session(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    history: InMemoryChatMessageHistory = Field(
        default_factory=InMemoryChatMessageHistory
    )
    state: SessionState = Field(default_factory=SessionState)

    def summarize_history(self, llm: Any) -> None:
        """Summarize older conversation history when it exceeds the threshold.

        Folds messages before the recent window into a compact summary stored
        in state.conversation_summary. The summary_cursor tracks how far
        we've summarized so we only process new messages each time.
        """
        if len(self.history.messages) <= SUMMARIZE_THRESHOLD:
            return

        summarize_up_to = len(self.history.messages) - RECENT_MESSAGES_KEEP
        if summarize_up_to <= self.state.summary_cursor:
            return

        new_messages = self.history.messages[
            self.state.summary_cursor : summarize_up_to
        ]
        lines: list[str] = []
        for msg in new_messages:
            role = "User" if isinstance(msg, HumanMessage) else "Assistant"
            lines.append(f"{role}: {msg.content}")

        existing_section = ""
        if self.state.conversation_summary:
            existing_section = (
                f"Previous summary:\n{self.state.conversation_summary}\n\n"
            )

        prompt = SUMMARIZE_PROMPT.format(
            existing_summary_section=existing_section,
            messages="\n".join(lines),
        )

        try:
            response = invoke_with_rate_limit(
                llm,
                [{"role": "user", "content": prompt}],
            )
            summary = strip_think_tags(str(response.content)).strip()
            if summary:
                self.state.conversation_summary = summary
                self.state.summary_cursor = summarize_up_to
                logger.info(
                    "Summarized %d messages (cursor=%d), summary=%d chars",
                    len(new_messages),
                    summarize_up_to,
                    len(summary),
                )
        except Exception:
            logger.warning("History summarization failed, skipping")

    def apply_tool_defaults(self, func_name: str, func_args: dict[str, Any]) -> None:
        """Fill tool args from session state when the LLM omits optional params."""
        if func_name == "run_backtest":
            last_cfg = self.state.last_strategy_config or {}
            for key in ("generated_code", "entry_rule", "exit_rule"):
                if not func_args.get(key):
                    func_args[key] = last_cfg.get(key, "")

    def record_artifact(self, artifact: ArtifactData) -> None:
        """Extract key data from a captured artifact into the session state."""
        state = self.state
        payload = artifact.payload

        if artifact.type == ArtifactType.STRATEGY_PLAN:
            config = payload.get("config", {})
            state.last_strategy_config = {
                "entry_rule": config.get("entryRule", ""),
                "exit_rule": config.get("exitRule", ""),
                "symbol_count": config.get("symbolCount", 0),
                "start_date": config.get("startDate", ""),
                "end_date": config.get("endDate", ""),
                "max_positions": config.get("maxPositions", 10),
                "generated_code": payload.get("generatedCode", ""),
            }
            label = (
                f"{config.get('entryRule', '?')} / {config.get('exitRule', '?')}, "
                f"{config.get('symbolCount', '?')} stocks"
            )
            state.add_artifact(ArtifactType.STRATEGY_PLAN, label)

        elif artifact.type == ArtifactType.BACKTEST:
            metrics_list = payload.get("metrics", [])
            state.last_backtest_summary = {
                m["label"]: m["value"]
                for m in metrics_list
                if "label" in m and "value" in m
            }
            m = state.last_backtest_summary
            label = (
                f"{m.get('Total Return', '?')} return, "
                f"{m.get('Sharpe Ratio', '?')} Sharpe, "
                f"{m.get('Trades', '?')} trades"
            )
            state.add_artifact(ArtifactType.BACKTEST, label)

        elif artifact.type == ArtifactType.DATA_EXPLORATION:
            metrics = payload.get("metrics", [])
            top_movers = payload.get("topMovers", [])
            state.last_exploration_summary = {
                "metrics_count": len(metrics),
                "top_movers": [
                    {
                        "symbol": mv.get("symbol", ""),
                        "return": mv.get("returnPct", ""),
                    }
                    for mv in top_movers[:5]
                ],
            }
            label = f"{len(metrics)} metrics, {len(top_movers)} movers analyzed"
            state.add_artifact(ArtifactType.DATA_EXPLORATION, label)
