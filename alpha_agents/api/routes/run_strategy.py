"""Direct strategy execution endpoint -- bypasses the LLM.

After backtesting, records the artifact in the shared agent session
and runs the core analysis pipeline so subsequent chat messages have
full context.
"""

from __future__ import annotations

import datetime
import logging
import time

from fastapi import APIRouter, HTTPException

from alpha_agents.agent.timeline import TimelineRecorder
from alpha_agents.analysis.executors import run_core_analysis_pipeline
from alpha_agents.analysis.store import AnalysisStore
from alpha_agents.api.deps import agent
from alpha_agents.api.schemas import (
    ArtifactData,
    ArtifactType,
    ChatResponse,
    RunStrategyRequest,
)
from alpha_agents.backtest.engine import BacktestEngine
from alpha_agents.backtest.models import FillTiming, StrategyConfig
from alpha_agents.backtest.results import build_backtest_payload
from alpha_agents.data.query import DataQueryWrapper

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/run-strategy", response_model=ChatResponse)
async def run_strategy(request: RunStrategyRequest) -> ChatResponse:
    try:
        recorder = TimelineRecorder()
        recorder.record(
            "Receive Strategy Config",
            f"{len(request.symbols)} symbols, {request.start_date} to {request.end_date}",
        )

        config = StrategyConfig(
            universe=request.symbols,
            start_date=datetime.date.fromisoformat(request.start_date),
            end_date=datetime.date.fromisoformat(request.end_date),
            entry_rule=request.entry_rule,
            exit_rule=request.exit_rule,
            max_positions=request.max_positions,
            fill_timing=FillTiming(request.fill_timing),
            trading_fee_pct=request.trading_fee_pct,
            generated_code=request.generated_code,
        )

        recorder.record("Run Backtest Engine", "Executing strategy on historical data")
        start = time.monotonic()
        engine = BacktestEngine()
        result = engine.run(config)
        elapsed = time.monotonic() - start
        recorder.record(
            "Backtest Complete",
            f"{result.metrics.num_trades} trades in {elapsed:.1f}s",
        )

        payload = build_backtest_payload(result)
        payload["validationTimeline"] = recorder.build()

        artifact_data = ArtifactData(type=ArtifactType.BACKTEST, payload=payload)

        session = agent._get_session(request.session_id)
        session.state.last_strategy_config = {
            "entry_rule": request.entry_rule,
            "exit_rule": request.exit_rule,
            "symbol_count": len(request.symbols),
            "start_date": request.start_date,
            "end_date": request.end_date,
            "max_positions": request.max_positions,
            "generated_code": request.generated_code,
        }
        session.record_artifact(artifact_data)

        m = result.metrics
        summary = (
            f"Backtest completed via /run-strategy: "
            f"{len(request.symbols)} symbols, "
            f"{request.start_date} to {request.end_date}. "
            f"Return {m.total_return_pct:+.1f}%, "
            f"Sharpe {m.sharpe_ratio:.2f}, "
            f"Max DD {m.max_drawdown_pct:.1f}%, "
            f"{m.num_trades} trades."
        )
        session.history.add_user_message(
            f"[System] User ran a backtest: {request.entry_rule} / {request.exit_rule}"
        )
        session.history.add_ai_message(summary)

        try:
            q = DataQueryWrapper()
            price_data = q.get_bars(
                request.symbols[:20],
                request.start_date,
                request.end_date,
            )
            store = AnalysisStore()
            store.seed_from_backtest(result, price_data)
            run_core_analysis_pipeline(store)
            session.state.analysis_store = store
            logger.info(
                "Post-backtest pipeline complete: %d artifacts",
                len(store.list_artifacts()),
            )
        except Exception:
            logger.exception("Post-backtest analysis pipeline failed (non-fatal)")

        return ChatResponse(
            session_id=request.session_id,
            message=payload.get("explanation", ["Backtest complete."])[0],
            data=artifact_data,
        )
    except Exception as e:
        logger.exception("Run strategy failed")
        raise HTTPException(status_code=500, detail=str(e))
