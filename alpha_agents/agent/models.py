"""Data models for the K2 agent session state."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from alpha_agents.agent.constants import MAX_ARTIFACT_INDEX_ENTRIES
from alpha_agents.api.schemas import ArtifactType

if TYPE_CHECKING:
    pass


class ArtifactIndexEntry(BaseModel):
    id: int
    type: str
    label: str


class SessionState(BaseModel):
    """Structured memory that persists across turns within a session.

    Tier 1 (active state) — always injected into the system prompt:
        last_strategy_config, last_backtest_summary, last_exploration_summary
    Tier 2 (index) — available on demand via recall_artifact tool:
        artifact_index
    """

    model_config = {"arbitrary_types_allowed": True}

    last_strategy_config: dict[str, Any] | None = None
    last_backtest_summary: dict[str, str] | None = None
    last_exploration_summary: dict[str, Any] | None = None
    conversation_summary: str | None = None
    summary_cursor: int = 0
    artifact_index: list[ArtifactIndexEntry] = Field(default_factory=list)
    analysis_store: Any = None

    def add_artifact(self, artifact_type: ArtifactType, label: str) -> None:
        entry = ArtifactIndexEntry(
            id=len(self.artifact_index) + 1,
            type=artifact_type.value,
            label=label[:120],
        )
        self.artifact_index.append(entry)
        if len(self.artifact_index) > MAX_ARTIFACT_INDEX_ENTRIES:
            self.artifact_index = self.artifact_index[-MAX_ARTIFACT_INDEX_ENTRIES:]

    def format_active_context(self) -> str:
        """Format Tier 1 active state as a compact block for system prompt injection."""
        lines: list[str] = []
        if self.last_exploration_summary:
            s = self.last_exploration_summary
            movers = s.get("top_movers", [])
            mover_str = ", ".join(f"{m['symbol']}({m['return']})" for m in movers[:3])
            lines.append(
                f"- Last exploration: {s.get('metrics_count', '?')} metrics"
                + (f", top movers: {mover_str}" if mover_str else "")
            )
        if self.last_strategy_config:
            c = self.last_strategy_config
            lines.append(
                f"- Last strategy: {c.get('entry_rule', '?')} / "
                f"{c.get('exit_rule', '?')}, "
                f"{c.get('symbol_count', '?')} stocks, "
                f"{c.get('start_date', '?')} to {c.get('end_date', '?')}"
            )
        if self.last_backtest_summary:
            m = self.last_backtest_summary
            lines.append(
                f"- Last backtest: {m.get('Total Return', '?')} return, "
                f"{m.get('Sharpe Ratio', '?')} Sharpe, "
                f"{m.get('Max Drawdown', '?')} max DD, "
                f"{m.get('Trades', '?')} trades"
            )
        if self.analysis_store is not None:
            store = self.analysis_store
            n_artifacts = len(store.list_artifacts())
            if n_artifacts > 0:
                lines.append(
                    f"- Post-backtest analysis: {n_artifacts} core analysis tasks completed"
                )
        if self.artifact_index:
            lines.append(
                f"- Total artifacts produced this session: {len(self.artifact_index)}"
            )
        if not lines:
            return ""
        return "## Active Session Context\n" + "\n".join(lines)
