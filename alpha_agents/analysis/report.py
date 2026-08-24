"""Report assembly helpers.

Builds the final ``analysis_notebook`` artifact payload by resolving
chart and table refs from the AnalysisStore into renderable sections.
"""

from __future__ import annotations

from typing import Any

from alpha_agents.analysis.notebook import NotebookManager
from alpha_agents.analysis.store import AnalysisStore


def build_analysis_notebook_payload(
    store: AnalysisStore,
    notebook: NotebookManager,
    narrative: str | None = None,
) -> dict[str, Any]:
    """Assemble the final analysis_notebook artifact payload.

    Combines all notebook blocks with an optional synthesis narrative
    and an artifact index for traceability.
    """
    if narrative:
        notebook.add_text("Synthesis", narrative)

    artifact_ids = store.list_artifacts()
    artifacts_index = []
    for aid in artifact_ids:
        artifact = store.get_artifact(aid)
        if artifact is None:
            continue
        artifacts_index.append(
            {
                "artifact_id": artifact.artifact_id,
                "task_type": artifact.task_type,
                "title": artifact.title,
                "outputs": [
                    {
                        "kind": o.kind,
                        "label": o.label,
                        **({"dataRef": o.dataRef} if o.dataRef else {}),
                        **({"chartRef": o.chartRef} if o.chartRef else {}),
                    }
                    for o in artifact.outputs
                ],
            }
        )

    payload = notebook.to_payload()
    payload["artifacts_index"] = artifacts_index
    return payload


_BASE_TABLES = [
    ("equity_curve", "Equity Curve"),
    ("drawdown_series", "Drawdown Series"),
    ("trades", "Trade Log"),
]


def populate_notebook_from_pipeline(
    store: AnalysisStore,
    notebook: NotebookManager,
) -> None:
    """Add blocks for seeded base tables and core analysis artifacts.

    Called after ``run_core_analysis_pipeline`` to populate the notebook
    with the deterministic results before any LLM interaction.
    """
    for table_name, label in _BASE_TABLES:
        df = store.get_table(table_name)
        if df is not None and not df.empty:
            notebook.add_table(
                title=label,
                data_ref=table_name,
                columns=list(df.columns),
                preview_rows=df.head(5).to_dict(orient="records"),
            )

    for aid in store.list_artifacts():
        artifact = store.get_artifact(aid)
        if artifact is None:
            continue

        notebook.add_text(
            artifact.title,
            "\n".join(f"- {b}" for b in artifact.summary.summary_bullets),
        )
        notebook.add_artifact_blocks(artifact, store=store)


def resolve_chart_ref(store: AnalysisStore, chart_ref: str) -> dict[str, Any] | None:
    """Resolve a chart ref into a full chart spec for frontend rendering."""
    spec = store.get_chart(chart_ref)
    if spec is None:
        return None
    return {
        "ref_id": chart_ref,
        "kind": "chart",
        "chartType": spec.get("chartType"),
        "payload": spec.get("data", []),
    }


def resolve_table_ref(
    store: AnalysisStore, table_ref: str, max_rows: int = 50
) -> dict[str, Any] | None:
    """Resolve a table ref into a renderable payload for the frontend."""
    df = store.get_table(table_ref)
    if df is None:
        return None
    return {
        "ref_id": table_ref,
        "kind": "table",
        "payload": {
            "columns": list(df.columns),
            "rows": df.head(max_rows).to_dict(orient="records"),
        },
    }
