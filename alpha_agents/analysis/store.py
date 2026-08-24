"""In-memory database for a post-backtest analysis session.

The AnalysisStore is the central data bus.  It holds four kinds of entries:

* **tables**  named ``pd.DataFrame`` objects (backtest results, computed outputs)
* **charts**  named chart-spec dicts (ready for frontend rendering)
* **metrics**  named scalar values (Sharpe, CAGR, breakeven cost …)
* **artifacts**  completed ``AnalysisArtifact`` objects keyed by artifact_id

Every component that touches data reads from / writes to the store.
The orchestrator reads *only* artifact summaries and the schema — never raw tables.
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from alpha_agents.analysis.models import AnalysisArtifact
from alpha_agents.backtest.models import BacktestResult

logger = logging.getLogger(__name__)

SCHEMA_PREVIEW_ROWS = 3


class AnalysisStore:
    """Session-scoped in-memory store for analysis data."""

    def __init__(self) -> None:
        self._tables: dict[str, pd.DataFrame] = {}
        self._charts: dict[str, dict[str, Any]] = {}
        self._metrics: dict[str, float | str] = {}
        self._artifacts: dict[str, AnalysisArtifact] = {}
        self._artifact_counter: int = 0

    # ------------------------------------------------------------------
    # Tables
    # ------------------------------------------------------------------

    def put_table(self, name: str, df: pd.DataFrame) -> str:
        """Store a DataFrame and return the name as ref_id."""
        self._tables[name] = df
        logger.debug("Store: put_table %s (%d rows)", name, len(df))
        return name

    def get_table(self, name: str) -> pd.DataFrame | None:
        return self._tables.get(name)

    def list_tables(self) -> list[str]:
        return list(self._tables.keys())

    # ------------------------------------------------------------------
    # Charts
    # ------------------------------------------------------------------

    def put_chart(self, name: str, spec: dict[str, Any]) -> str:
        """Store a chart spec and return the name as ref_id."""
        self._charts[name] = spec
        logger.debug("Store: put_chart %s", name)
        return name

    def get_chart(self, name: str) -> dict[str, Any] | None:
        return self._charts.get(name)

    def list_charts(self) -> list[str]:
        return list(self._charts.keys())

    # ------------------------------------------------------------------
    # Metrics
    # ------------------------------------------------------------------

    def put_metric(self, name: str, value: float | str) -> str:
        """Store a scalar metric and return the name as ref_id."""
        self._metrics[name] = value
        return name

    def get_metric(self, name: str) -> float | str | None:
        return self._metrics.get(name)

    def list_metrics(self) -> dict[str, float | str]:
        return dict(self._metrics)

    # ------------------------------------------------------------------
    # Artifacts
    # ------------------------------------------------------------------

    def next_artifact_id(self) -> str:
        """Generate the next sequential artifact ID."""
        self._artifact_counter += 1
        return f"a_{self._artifact_counter:03d}"

    def put_artifact(self, artifact: AnalysisArtifact) -> str:
        """Store a completed analysis artifact and return its ID."""
        self._artifacts[artifact.artifact_id] = artifact
        logger.debug("Store: put_artifact %s", artifact.artifact_id)
        return artifact.artifact_id

    def get_artifact(self, artifact_id: str) -> AnalysisArtifact | None:
        return self._artifacts.get(artifact_id)

    def list_artifacts(self) -> list[str]:
        return list(self._artifacts.keys())

    def get_all_artifact_summaries(self) -> dict[str, dict[str, Any]]:
        """Return {artifact_id: summary_dict} for all stored artifacts.

        This is the only artifact data the orchestrator should read.
        """
        return {
            aid: {
                "artifact_id": a.artifact_id,
                "task_type": a.task_type,
                "title": a.title,
                "question": a.question,
                "summary_bullets": a.summary.summary_bullets,
                "claims": [c.model_dump() for c in a.summary.claims],
                "refs": a.summary.refs,
                "plausibility_flags": a.summary.plausibility_flags,
                "assumptions": a.assumptions,
                "limitations": a.limitations,
            }
            for aid, a in self._artifacts.items()
        }

    # ------------------------------------------------------------------
    # Schema (discovery — no raw data returned)
    # ------------------------------------------------------------------

    def schema(self) -> dict[str, Any]:
        """Full schema of everything in the store.

        Returns metadata + small previews for tables, chart summaries,
        metric values, and artifact IDs.  Does NOT return raw data.
        """
        tables_schema: dict[str, Any] = {}
        for name, df in self._tables.items():
            head_rows = df.head(SCHEMA_PREVIEW_ROWS)
            tables_schema[name] = {
                "columns": {col: str(dtype) for col, dtype in df.dtypes.items()},
                "rows": len(df),
                "head": head_rows.to_dict(orient="records"),
            }

        charts_schema: dict[str, Any] = {}
        for name, spec in self._charts.items():
            charts_schema[name] = {
                "chartType": spec.get("chartType"),
                "title": spec.get("title"),
                "data_points": len(spec.get("data", [])),
            }

        return {
            "tables": tables_schema,
            "metrics": dict(self._metrics),
            "charts": charts_schema,
            "artifacts": self.list_artifacts(),
        }

    # ------------------------------------------------------------------
    # Seeding from a completed backtest
    # ------------------------------------------------------------------

    def seed_from_backtest(
        self, result: BacktestResult, price_data: pd.DataFrame
    ) -> None:
        """Convert a BacktestResult into named DataFrames and metrics.

        After this call, ``schema()`` will expose:
        - tables: equity_curve, drawdown_series, trades, price_data
        - metrics: all fields from BacktestMetrics
        """
        self.put_table(
            "equity_curve",
            pd.DataFrame(
                [
                    {"date": p.date.isoformat(), "value": p.value}
                    for p in result.equity_curve
                ]
            ),
        )

        self.put_table(
            "drawdown_series",
            pd.DataFrame(
                [
                    {"date": p.date.isoformat(), "value": p.value}
                    for p in result.drawdown_series
                ]
            ),
        )

        trade_records = []
        for t in result.trades:
            d = t.model_dump()
            d["side"] = d["side"].value if hasattr(d["side"], "value") else d["side"]
            d["entry_date"] = str(d["entry_date"])
            d["exit_date"] = str(d["exit_date"])
            trade_records.append(d)
        self.put_table("trades", pd.DataFrame(trade_records))

        self.put_table("price_data", price_data)

        for field, value in result.metrics.model_dump().items():
            self.put_metric(field, value)

        logger.info(
            "Store seeded: %d tables, %d metrics",
            len(self._tables),
            len(self._metrics),
        )
