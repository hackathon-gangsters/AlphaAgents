"""Append-only analysis notebook: block creation and management.

The notebook is the chronological source of truth for an analysis session.
Blocks are never mutated — only appended. Each block gets a unique sequential
ID from this manager.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from alpha_agents.analysis.models import AnalysisArtifact, NotebookBlock

if TYPE_CHECKING:
    from alpha_agents.analysis.store import AnalysisStore


class NotebookManager:
    """Manages the append-only list of notebook blocks for one analysis session."""

    def __init__(self) -> None:
        self._blocks: list[NotebookBlock] = []
        self._counter: int = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"blk_{self._counter:03d}"

    @property
    def blocks(self) -> list[NotebookBlock]:
        """Return a copy of the block list (prevents external mutation)."""
        return list(self._blocks)

    def __len__(self) -> int:
        return len(self._blocks)

    # ------------------------------------------------------------------
    # Generic block creation
    # ------------------------------------------------------------------

    def add_block(
        self,
        kind: str,
        title: str,
        content: dict[str, Any] | None = None,
        data_ref: str | None = None,
    ) -> NotebookBlock:
        """Append a block and return it."""
        block = NotebookBlock(
            id=self._next_id(),
            kind=kind,  # type: ignore[arg-type]
            title=title,
            dataRef=data_ref,
            content=content or {},
        )
        self._blocks.append(block)
        return block

    # ------------------------------------------------------------------
    # Convenience helpers for common block kinds
    # ------------------------------------------------------------------

    def add_text(
        self, title: str, body: str, refs: list[str] | None = None
    ) -> NotebookBlock:
        """Append a text/narrative block (also used for planning steps)."""
        return self.add_block("text", title, content={"body": body, "refs": refs or []})

    def add_metric(self, title: str, label: str, value: str | float) -> NotebookBlock:
        return self.add_block("metric", title, content={"label": label, "value": value})

    def add_table(
        self,
        title: str,
        data_ref: str,
        columns: list[str],
        preview_rows: list[dict[str, Any]] | None = None,
    ) -> NotebookBlock:
        return self.add_block(
            "table",
            title,
            content={"columns": columns, "rows": preview_rows or []},
            data_ref=data_ref,
        )

    def add_chart(
        self,
        title: str,
        data_ref: str,
        chart_spec: dict[str, Any],
    ) -> NotebookBlock:
        return self.add_block("chart", title, content=chart_spec, data_ref=data_ref)

    def add_error(self, title: str, error_type: str, message: str) -> NotebookBlock:
        return self.add_block(
            "error", title, content={"errorType": error_type, "message": message}
        )

    # ------------------------------------------------------------------
    # Bulk helpers
    # ------------------------------------------------------------------

    def add_artifact_blocks(
        self,
        artifact: AnalysisArtifact,
        store: AnalysisStore | None = None,
    ) -> list[NotebookBlock]:
        """Convert an AnalysisArtifact's outputs into notebook blocks.

        If *store* is provided, chart blocks include the full spec (data,
        xKey, yKey) so the frontend can render them immediately.
        """
        added: list[NotebookBlock] = []
        for output in artifact.outputs:
            if output.kind == "table" and output.dataRef:
                preview = output.preview
                cols = (
                    preview.columns if preview and hasattr(preview, "columns") else []
                )
                rows = preview.rows if preview and hasattr(preview, "rows") else []
                blk = self.add_table(output.label, output.dataRef, cols, rows)
                added.append(blk)
            elif output.kind == "chart" and output.chartRef:
                chart_spec: dict[str, Any] = {"chartType": output.chartType}
                if store is not None:
                    full_spec = store.get_chart(output.chartRef)
                    if full_spec is not None:
                        chart_spec = full_spec
                blk = self.add_chart(output.label, output.chartRef, chart_spec)
                added.append(blk)
        return added

    def to_payload(self) -> dict[str, Any]:
        """Build the ``analysis_notebook`` artifact payload."""
        return {"blocks": [b.model_dump() for b in self._blocks]}
