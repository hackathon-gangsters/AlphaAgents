"""Unit tests for NotebookManager."""

from alpha_agents.analysis.models import (
    AnalysisArtifact,
    ArtifactOutput,
    ArtifactSummary,
    TableOutputPreview,
)
from alpha_agents.analysis.notebook import NotebookManager


def _sample_artifact() -> AnalysisArtifact:
    return AnalysisArtifact(
        artifact_id="a_001",
        task_type="performance_attribution",
        title="Perf Attribution",
        question="Where did returns come from?",
        summary=ArtifactSummary(summary_bullets=["bullet"]),
        outputs=[
            ArtifactOutput(
                kind="table",
                label="PnL by Symbol",
                dataRef="pnl_by_symbol",
                preview=TableOutputPreview(
                    columns=["symbol", "pnl"],
                    rows=[{"symbol": "AAPL", "pnl": 9.8}],
                ),
            ),
            ArtifactOutput(
                kind="chart",
                label="PnL Waterfall",
                chartRef="pnl_waterfall",
                chartType="waterfall",
            ),
        ],
    )


# ------------------------------------------------------------------
# Block creation
# ------------------------------------------------------------------


class TestBlockCreation:
    def test_add_block_assigns_sequential_ids(self):
        nb = NotebookManager()
        b1 = nb.add_block("text", "A")
        b2 = nb.add_block("text", "B")
        b3 = nb.add_block("text", "C")
        assert b1.id == "blk_001"
        assert b2.id == "blk_002"
        assert b3.id == "blk_003"

    def test_add_text_block(self):
        nb = NotebookManager()
        blk = nb.add_text("Planning", "Step 1: classify")
        assert blk.kind == "text"
        assert blk.content["body"] == "Step 1: classify"

    def test_add_metric_block(self):
        nb = NotebookManager()
        blk = nb.add_metric("Sharpe", "sharpe_ratio", 1.32)
        assert blk.kind == "metric"
        assert blk.content["label"] == "sharpe_ratio"
        assert blk.content["value"] == 1.32

    def test_add_table_block(self):
        nb = NotebookManager()
        blk = nb.add_table(
            "Trades", "trades_ref", ["symbol", "pnl"], [{"symbol": "AAPL", "pnl": 9.8}]
        )
        assert blk.kind == "table"
        assert blk.dataRef == "trades_ref"
        assert blk.content["columns"] == ["symbol", "pnl"]
        assert len(blk.content["rows"]) == 1

    def test_add_chart_block(self):
        nb = NotebookManager()
        blk = nb.add_chart("Equity", "eq_chart", {"chartType": "line"})
        assert blk.kind == "chart"
        assert blk.dataRef == "eq_chart"
        assert blk.content["chartType"] == "line"

    def test_add_error_block(self):
        nb = NotebookManager()
        blk = nb.add_error("Code Failed", "ZeroDivisionError", "division by zero")
        assert blk.kind == "error"
        assert blk.content["errorType"] == "ZeroDivisionError"
        assert blk.content["message"] == "division by zero"


# ------------------------------------------------------------------
# Append-only behaviour
# ------------------------------------------------------------------


class TestAppendOnly:
    def test_blocks_property_returns_copy(self):
        nb = NotebookManager()
        nb.add_text("A", "body")
        blocks = nb.blocks
        blocks.clear()
        assert len(nb) == 1

    def test_len(self):
        nb = NotebookManager()
        assert len(nb) == 0
        nb.add_text("A", "body")
        nb.add_text("B", "body")
        assert len(nb) == 2


# ------------------------------------------------------------------
# Artifact blocks
# ------------------------------------------------------------------


class TestArtifactBlocks:
    def test_creates_table_and_chart(self):
        nb = NotebookManager()
        added = nb.add_artifact_blocks(_sample_artifact())
        assert len(added) == 2
        kinds = [b.kind for b in added]
        assert "table" in kinds
        assert "chart" in kinds

    def test_skips_outputs_with_missing_refs(self):
        artifact = AnalysisArtifact(
            artifact_id="a_002",
            task_type="test",
            title="Test",
            question="?",
            summary=ArtifactSummary(),
            outputs=[
                ArtifactOutput(kind="table", label="No Ref"),
                ArtifactOutput(kind="chart", label="No Ref Either"),
            ],
        )
        nb = NotebookManager()
        added = nb.add_artifact_blocks(artifact)
        assert len(added) == 0


# ------------------------------------------------------------------
# Payload
# ------------------------------------------------------------------


class TestPayload:
    def test_to_payload_structure(self):
        nb = NotebookManager()
        nb.add_text("A", "body a")
        nb.add_metric("B", "sharpe", 1.0)
        payload = nb.to_payload()
        assert "blocks" in payload
        assert len(payload["blocks"]) == 2
        assert payload["blocks"][0]["id"] == "blk_001"
        assert payload["blocks"][0]["kind"] == "text"
