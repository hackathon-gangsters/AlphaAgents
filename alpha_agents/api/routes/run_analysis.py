"""Direct post-backtest analysis endpoint -- bypasses intent classification.

Runs the AnalysisPipelineOrchestrator directly on the session's
existing AnalysisStore.  Requires a backtest to have been run first.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from alpha_agents.analysis.notebook import NotebookManager
from alpha_agents.analysis.pipeline import AnalysisPipelineOrchestrator
from alpha_agents.api.deps import agent
from alpha_agents.api.schemas import (
    ArtifactData,
    ArtifactType,
    ChatResponse,
    RunAnalysisRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/run-analysis", response_model=ChatResponse)
async def run_analysis(request: RunAnalysisRequest) -> ChatResponse:
    try:
        session = agent._get_session(request.session_id)

        if session.state.analysis_store is None:
            raise HTTPException(
                status_code=400,
                detail="No backtest results in session. Run a backtest first.",
            )

        store = session.state.analysis_store
        notebook = NotebookManager()
        pipeline = AnalysisPipelineOrchestrator(
            llm=agent.llm,
            store=store,
            user_message=request.message,
            notebook=notebook,
        )

        narrative = await pipeline.run()
        payload = pipeline.build_payload()

        session.history.add_user_message(
            f"[System] User requested analysis: {request.message}"
        )
        session.history.add_ai_message(narrative)

        return ChatResponse(
            session_id=request.session_id,
            message=narrative,
            data=ArtifactData(
                type=ArtifactType.POST_BACKTEST_ANALYSIS, payload=payload
            ),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Run analysis failed")
        raise HTTPException(status_code=500, detail=str(e))
