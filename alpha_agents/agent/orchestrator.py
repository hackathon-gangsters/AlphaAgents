"""Alpha Agents agent orchestrator."""

from __future__ import annotations

import asyncio
import concurrent.futures
import datetime
import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from alpha_agents.agent import gemini_compat  # noqa: F401  (applies patch on import)
from alpha_agents.agent.constants import MAX_TOOL_ITERATIONS
from alpha_agents.agent.prompts import (
    CLASSIFICATION_PROMPT,
    INTENT_PROMPTS,
)
from alpha_agents.agent.session import Session
from alpha_agents.agent.timeline import (
    TimelineRecorder,
    build_llm_timeline_content,
    build_request_timeline_content,
)
from alpha_agents.agent.utils import (
    TOOL_SCHEMAS,
    ainvoke_with_rate_limit,
    astream_with_rate_limit,
    build_artifact_from_json,
    compact_backtest_context,
    compact_strategy_context,
    execute_tool,
    extract_narrative,
    get_tool_step_label,
    invoke_with_rate_limit,
    parse_fn_call,
    parse_intent_response,
    strip_think_tags,
    summarize_tool_result,
)
from alpha_agents.analysis.executors import run_core_analysis_pipeline
from alpha_agents.analysis.notebook import NotebookManager
from alpha_agents.analysis.pipeline import AnalysisPipelineOrchestrator
from alpha_agents.analysis.store import AnalysisStore
from alpha_agents.api.schemas import (
    ArtifactData,
    ArtifactType,
    ChatResult,
    DataExplorationPayload,
    ValidationTimelineEntry,
    StreamEvent,
    StreamEventType,
)
from alpha_agents.backtest.models import (
    BacktestMetrics,
    BacktestResult,
    Side,
    StrategyConfig,
    TimeSeriesPoint,
    Trade,
)
from alpha_agents.config import (
    GEMINI_API_KEY,
    GEMINI_BASE_URL,
    GEMINI_MODEL,
    GEMINI_TIMEOUT,
)
from alpha_agents.data.query import DataQueryWrapper, compact_exploration_context

logger = logging.getLogger(__name__)

PRICE_SUMMARY_ENFORCEMENT_MESSAGE = (
    "You must call get_price_summary before giving the final answer for "
    "data_exploration. Use explicit symbols or sector/industry filters "
    "based on the conversation, then provide a concise plain-English narrative."
)


class ValidationTeamAgent:
    """Agent with a manual loop supporting structured and text-form tool calling."""

    def __init__(self) -> None:
        self.llm = ChatOpenAI(
            api_key=GEMINI_API_KEY,
            base_url=GEMINI_BASE_URL,
            model=GEMINI_MODEL,
            timeout=GEMINI_TIMEOUT,
            max_retries=3,
        )
        self._sessions: dict[str, Session] = {}
        self._current_session: Session | None = None

    def chat(self, session_id: str, message: str) -> ChatResult:
        session = self._get_session(session_id)
        self._current_session = session
        session.summarize_history(self.llm)
        intent = self._classify_intent(message, session)
        intent = self._redirect_intent(intent, session)

        if intent == ArtifactType.POST_BACKTEST_ANALYSIS:
            return self._chat_post_backtest_analysis(session, message, intent)

        messages = self._build_messages(intent, session, message)

        final_text, captured_artifact, timeline = self._agentic_loop(
            messages, intent, session
        )

        session.history.add_user_message(message)

        artifact = captured_artifact
        if artifact:
            session.record_artifact(artifact)
            self._attach_timeline(artifact, timeline, intent)
        if artifact:
            narrative = extract_narrative(final_text)
            session.history.add_ai_message(narrative)
            return ChatResult(message=narrative, intent=intent, data=artifact)

        session.history.add_ai_message(final_text)
        return ChatResult(message=final_text, intent=intent, data=None)

    async def chat_stream(
        self, session_id: str, message: str
    ) -> AsyncGenerator[StreamEvent, None]:
        """Stream chat events over WebSocket."""
        try:
            session = self._get_session(session_id)
            self._current_session = session
            session.summarize_history(self.llm)

            intent = await self._aclassify_intent(message, session)
            intent = self._redirect_intent(intent, session)
            yield StreamEvent(type=StreamEventType.INTENT, payload=intent.value)
            yield StreamEvent(
                type=StreamEventType.TIMELINE,
                payload=ValidationTimelineEntry(
                    label="Classify User Intent", content=intent.value
                ).model_dump_json(),
            )

            if intent == ArtifactType.POST_BACKTEST_ANALYSIS:
                messages = self._build_messages(intent, session, message)
                async for event in self._run_post_backtest_analysis(
                    messages, session, message
                ):
                    yield event
                return

            messages = self._build_messages(intent, session, message)
            logger.info("Streaming agentic loop for intent: %s", intent.value)
            captured_artifact: ArtifactData | None = None

            for _ in range(MAX_TOOL_ITERATIONS):
                full_response = None
                try:
                    async for chunk in astream_with_rate_limit(
                        self.llm,
                        messages,
                        tools=TOOL_SCHEMAS,
                        tool_choice="auto",
                    ):
                        full_response = (
                            chunk if full_response is None else full_response + chunk
                        )
                        if chunk.content:
                            yield StreamEvent(
                                type=StreamEventType.TEXT_DELTA,
                                payload=chunk.content,
                            )
                except Exception:
                    logger.warning("Streaming failed, falling back to non-streaming")
                    full_response = await ainvoke_with_rate_limit(
                        self.llm,
                        messages,
                        tools=TOOL_SCHEMAS,
                        tool_choice="auto",
                    )

                content = str(full_response.content or "") if full_response else ""

                # --- Structured tool calls (OpenAI format) ---
                if full_response and full_response.tool_calls:
                    logger.info(
                        "Stream: %d structured tool call(s)",
                        len(full_response.tool_calls),
                    )
                    messages.append(
                        {
                            "role": "assistant",
                            "content": content,
                            "tool_calls": full_response.tool_calls,
                            "additional_kwargs": full_response.additional_kwargs,
                        }
                    )
                    for tc in full_response.tool_calls:
                        func_name = tc["name"]
                        func_args = tc.get("args", {})
                        session.apply_tool_defaults(func_name, func_args)
                        step_label = get_tool_step_label(func_name)

                        yield StreamEvent(
                            type=StreamEventType.TIMELINE,
                            payload=ValidationTimelineEntry(
                                label=f"{step_label} Request",
                                content=build_request_timeline_content(
                                    content, func_args
                                ),
                            ).model_dump_json(),
                        )
                        yield StreamEvent(
                            type=StreamEventType.TOOL_START,
                            payload=json.dumps({"tool": func_name, "args": func_args}),
                        )

                        raw_result = await asyncio.to_thread(
                            execute_tool, func_name, func_args
                        )
                        logger.info("Tool %s -> %s chars", func_name, len(raw_result))
                        summary = summarize_tool_result(func_name, raw_result)
                        result, captured_artifact = self._process_tool_result(
                            func_name, raw_result, intent, captured_artifact
                        )

                        yield StreamEvent(
                            type=StreamEventType.TOOL_END,
                            payload=json.dumps({"tool": func_name, "summary": summary}),
                        )
                        yield StreamEvent(
                            type=StreamEventType.TIMELINE,
                            payload=ValidationTimelineEntry(
                                label=f"{step_label} Response",
                                content=summary,
                            ).model_dump_json(),
                        )

                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc["id"],
                                "content": result,
                            }
                        )
                    continue

                # --- K2 text-based FN_CALL=True ---
                parsed = parse_fn_call(content)
                if parsed:
                    func_name, func_args = parsed
                    logger.info("Stream: FN_CALL %s", func_name)
                    session.apply_tool_defaults(func_name, func_args)
                    step_label = get_tool_step_label(func_name)

                    yield StreamEvent(
                        type=StreamEventType.TIMELINE,
                        payload=ValidationTimelineEntry(
                            label=f"{step_label} Request",
                            content=build_request_timeline_content(content, func_args),
                        ).model_dump_json(),
                    )
                    yield StreamEvent(
                        type=StreamEventType.TOOL_START,
                        payload=json.dumps({"tool": func_name, "args": func_args}),
                    )

                    raw_result = await asyncio.to_thread(
                        execute_tool, func_name, func_args
                    )
                    logger.info("Tool %s -> %s chars", func_name, len(raw_result))
                    summary = summarize_tool_result(func_name, raw_result)
                    result, captured_artifact = self._process_tool_result(
                        func_name, raw_result, intent, captured_artifact
                    )

                    yield StreamEvent(
                        type=StreamEventType.TOOL_END,
                        payload=json.dumps({"tool": func_name, "summary": summary}),
                    )
                    yield StreamEvent(
                        type=StreamEventType.TIMELINE,
                        payload=ValidationTimelineEntry(
                            label=f"{step_label} Response", content=summary
                        ).model_dump_json(),
                    )

                    messages.append({"role": "assistant", "content": content})
                    messages.append(
                        {
                            "role": "user",
                            "content": f"Tool result for {func_name}: {result}",
                        }
                    )
                    continue

                # --- Enforce price summary ---
                if (
                    intent == ArtifactType.DATA_EXPLORATION
                    and captured_artifact is None
                ):
                    logger.info(
                        "Stream: data exploration missing get_price_summary; enforcing"
                    )
                    messages.append({"role": "assistant", "content": content})
                    messages.append(
                        {
                            "role": "user",
                            "content": PRICE_SUMMARY_ENFORCEMENT_MESSAGE,
                        }
                    )
                    yield StreamEvent(
                        type=StreamEventType.TIMELINE,
                        payload=ValidationTimelineEntry(
                            label="Enforce Price Summary Call",
                            content="Data exploration requires "
                            "get_price_summary before final analysis.",
                        ).model_dump_json(),
                    )
                    continue

                # --- Final response ---
                final_text = strip_think_tags(content)
                yield StreamEvent(
                    type=StreamEventType.TIMELINE,
                    payload=ValidationTimelineEntry(
                        label="Generate Final Analysis",
                        content=build_llm_timeline_content(content, final_text),
                    ).model_dump_json(),
                )

                session.history.add_user_message(message)
                if captured_artifact:
                    session.record_artifact(captured_artifact)
                    narrative = extract_narrative(final_text)
                    session.history.add_ai_message(narrative)
                    yield StreamEvent(
                        type=StreamEventType.ARTIFACT,
                        payload=captured_artifact.model_dump_json(),
                    )
                    yield StreamEvent(type=StreamEventType.DONE, payload=narrative)
                else:
                    session.history.add_ai_message(final_text)
                    yield StreamEvent(type=StreamEventType.DONE, payload=final_text)
                return

            # Max iterations reached
            logger.warning("Stream: max tool iterations reached")
            fallback = strip_think_tags(str(messages[-1].get("content", "")))
            session.history.add_user_message(message)
            session.history.add_ai_message(fallback)
            if captured_artifact:
                session.record_artifact(captured_artifact)
                yield StreamEvent(
                    type=StreamEventType.ARTIFACT,
                    payload=captured_artifact.model_dump_json(),
                )
            yield StreamEvent(type=StreamEventType.DONE, payload=fallback)

        except Exception as e:
            logger.exception("Stream chat failed")
            yield StreamEvent(type=StreamEventType.ERROR, payload=str(e))

    # Agentic loop
    def _agentic_loop(
        self,
        messages: list[dict[str, Any]],
        intent: ArtifactType,
        session: Session,
    ) -> tuple[str, ArtifactData | None, list[dict[str, str]]]:
        """Call K2, execute tool calls, repeat until K2 produces final text."""
        logger.info("Agentic loop started for intent: %s", intent.value)
        logger.info("Messages: %s", messages)
        captured_artifact: ArtifactData | None = None
        recorder = TimelineRecorder()

        # Agentic loop
        for _ in range(MAX_TOOL_ITERATIONS):
            response = invoke_with_rate_limit(
                self.llm,
                messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
            )
            content = str(response.content or "")

            # Handle tool call structures
            # OpenAI structured tool_calls
            if response.tool_calls:
                logger.info(
                    "K2 returned %d structured tool call(s)", len(response.tool_calls)
                )
                messages.append(
                    {
                        "role": "assistant",
                        "content": content,
                        "tool_calls": response.tool_calls,
                        "additional_kwargs": response.additional_kwargs,
                    }
                )
                for tc in response.tool_calls:
                    result, captured_artifact = self._execute_and_record_tool(
                        tc["name"],
                        tc.get("args", {}),
                        content,
                        intent,
                        recorder,
                        captured_artifact,
                        session,
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": result,
                        }
                    )
                continue

            # K2 specific text-based FN_CALL=True
            parsed = parse_fn_call(content)
            if parsed:
                func_name, func_args = parsed
                logger.info("K2 returned FN_CALL: %s", func_name)
                result, captured_artifact = self._execute_and_record_tool(
                    func_name,
                    func_args,
                    content,
                    intent,
                    recorder,
                    captured_artifact,
                    session,
                )
                messages.append({"role": "assistant", "content": content})
                messages.append(
                    {
                        "role": "user",
                        "content": f"Tool result for {func_name}: {result}",
                    }
                )
                continue

            # No tool call -- final response
            if intent == ArtifactType.DATA_EXPLORATION and captured_artifact is None:
                self._enforce_price_summary(messages, content, recorder)
                continue

            final_response = strip_think_tags(content)
            recorder.record(
                "Generate Final Analysis",
                build_llm_timeline_content(content, final_response),
            )
            return final_response, captured_artifact, recorder.build()

        logger.warning("Max tool iterations reached")
        fallback_response = strip_think_tags(str(messages[-1].get("content", "")))
        return fallback_response, captured_artifact, recorder.build()

    def _execute_and_record_tool(
        self,
        func_name: str,
        func_args: dict[str, Any],
        raw_content: str,
        intent: ArtifactType,
        recorder: TimelineRecorder,
        captured_artifact: ArtifactData | None,
        session: Session,
    ) -> tuple[str, ArtifactData | None]:
        """Execute a tool call, record it in the timeline, and capture artifacts."""
        session.apply_tool_defaults(func_name, func_args)
        step_label = get_tool_step_label(func_name)
        recorder.record(
            f"{step_label} Request",
            build_request_timeline_content(raw_content, func_args),
        )
        result = execute_tool(func_name, func_args)
        logger.info("Tool %s -> %s chars", func_name, len(result))
        recorder.record(
            f"{step_label} Response",
            summarize_tool_result(func_name, result),
        )
        return self._process_tool_result(func_name, result, intent, captured_artifact)

    def _process_tool_result(
        self,
        func_name: str,
        result: str,
        intent: ArtifactType,
        captured_artifact: ArtifactData | None,
    ) -> tuple[str, ArtifactData | None]:
        """Capture artifact and compact exploration context if applicable."""
        try:
            parsed_check = json.loads(result)
            if isinstance(parsed_check, dict) and "error" in parsed_check:
                return result, captured_artifact
        except (json.JSONDecodeError, Exception):
            pass

        if intent == ArtifactType.DATA_EXPLORATION and func_name == "get_price_summary":
            captured_artifact = build_artifact_from_json(
                result,
                ArtifactType.DATA_EXPLORATION,
                model=DataExplorationPayload,
                defaults={"message": ""},
                exclude_keys={"message"},
            )
            try:
                parsed = json.loads(result)
                if isinstance(parsed, dict):
                    result = json.dumps(compact_exploration_context(parsed))
            except (json.JSONDecodeError, Exception):
                pass
        elif intent == ArtifactType.STRATEGY_PLAN and func_name == "plan_strategy":
            captured_artifact = build_artifact_from_json(
                result,
                ArtifactType.STRATEGY_PLAN,
            )
            try:
                parsed = json.loads(result)
                if isinstance(parsed, dict):
                    result = json.dumps(compact_strategy_context(parsed))
            except (json.JSONDecodeError, Exception):
                pass
        elif intent == ArtifactType.BACKTEST and func_name == "run_backtest":
            captured_artifact = build_artifact_from_json(
                result,
                ArtifactType.BACKTEST,
            )
            self._run_post_backtest_pipeline(result)
            try:
                parsed = json.loads(result)
                if isinstance(parsed, dict):
                    result = json.dumps(compact_backtest_context(parsed))
            except (json.JSONDecodeError, Exception):
                pass
        return result, captured_artifact

    def _enforce_price_summary(
        self,
        messages: list[dict[str, Any]],
        content: str,
        recorder: TimelineRecorder,
    ) -> None:
        """Inject enforcement message when price summary is missing."""
        logger.info(
            "Data exploration response missing get_price_summary; enforcing tool call"
        )
        messages.append({"role": "assistant", "content": content})
        messages.append(
            {
                "role": "user",
                "content": PRICE_SUMMARY_ENFORCEMENT_MESSAGE,
            }
        )
        recorder.record(
            "Enforce Price Summary Call",
            "Data exploration requires get_price_summary before final analysis.",
        )

    def _attach_timeline(
        self,
        artifact: ArtifactData,
        timeline: list[dict[str, str]],
        intent: ArtifactType,
    ) -> None:
        timeline_entries = [{"label": "Classify User Intent", "content": intent.value}]
        timeline_entries.extend(timeline)
        artifact.payload["validationTimeline"] = timeline_entries

    def _redirect_intent(self, intent: ArtifactType, session: Session) -> ArtifactType:
        """Redirect intents when prerequisites are missing."""
        if (
            intent == ArtifactType.BACKTEST
            and session.state.last_strategy_config is None
        ):
            logger.info(
                "Redirecting backtest -> strategy_plan (no strategy in session)"
            )
            return ArtifactType.STRATEGY_PLAN
        if (
            intent == ArtifactType.POST_BACKTEST_ANALYSIS
            and session.state.analysis_store is None
        ):
            if session.state.last_strategy_config is not None:
                logger.info(
                    "Redirecting post_backtest_analysis -> backtest "
                    "(strategy exists but no backtest run yet)"
                )
                return ArtifactType.BACKTEST
            logger.info(
                "Redirecting post_backtest_analysis -> strategy_plan "
                "(no strategy or backtest in session)"
            )
            return ArtifactType.STRATEGY_PLAN
        return intent

    def _classify_intent(self, message: str, session: Session) -> ArtifactType:
        try:
            history_messages = self._build_classification_messages(message, session)
            response = invoke_with_rate_limit(self.llm, history_messages)
            return parse_intent_response(response)
        except (ValueError, Exception):
            logger.warning("Intent classification failed, defaulting to general")
            return ArtifactType.GENERAL

    async def _aclassify_intent(self, message: str, session: Session) -> ArtifactType:
        try:
            history_messages = self._build_classification_messages(message, session)
            response = await ainvoke_with_rate_limit(self.llm, history_messages)
            return parse_intent_response(response)
        except (ValueError, Exception):
            logger.warning("Intent classification failed, defaulting to general")
            return ArtifactType.GENERAL

    def _build_classification_messages(
        self, message: str, session: Session
    ) -> list[SystemMessage | HumanMessage]:
        history_messages: list[SystemMessage | HumanMessage] = [
            SystemMessage(content=CLASSIFICATION_PROMPT),
        ]
        for msg in session.history.messages[-6:]:
            if isinstance(msg, HumanMessage):
                history_messages.append(
                    HumanMessage(content=f"[prior user]: {msg.content}")
                )
            else:
                history_messages.append(
                    HumanMessage(content=f"[prior assistant]: {msg.content}")
                )
        history_messages.append(HumanMessage(content=message))
        return history_messages

    def _build_messages(
        self,
        intent: ArtifactType,
        session: Session,
        message: str,
    ) -> list[dict[str, Any]]:
        system_prompt = INTENT_PROMPTS.get(intent, INTENT_PROMPTS[ArtifactType.GENERAL])
        context_block = session.state.format_active_context()
        if context_block:
            system_prompt = f"{system_prompt}\n\n{context_block}"
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
        ]

        if session.state.conversation_summary:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"[Conversation summary]: {session.state.conversation_summary}"
                    ),
                }
            )
            messages.append(
                {
                    "role": "assistant",
                    "content": "Understood, I have the conversation context.",
                }
            )

        history = session.history.messages
        recent_start = session.state.summary_cursor
        for msg in history[recent_start:]:
            if isinstance(msg, HumanMessage):
                messages.append({"role": "user", "content": msg.content})
            else:
                messages.append({"role": "assistant", "content": msg.content})

        messages.append({"role": "user", "content": message})
        return messages

    # ------------------------------------------------------------------
    # Post-backtest analysis
    # ------------------------------------------------------------------

    def _run_post_backtest_pipeline(self, backtest_result_json: str) -> None:
        """Auto-run core analysis pipeline after a backtest completes.

        Called from _process_tool_result when run_backtest succeeds.
        Seeds the AnalysisStore and runs the 4 deterministic executors.
        The store is saved on the *current* session (looked up via _current_session).
        """
        try:
            parsed = json.loads(backtest_result_json)
            if not isinstance(parsed, dict) or "error" in parsed:
                return

            trades_raw = parsed.get("trades", [])
            equity_raw = parsed.get("equityCurve", [])
            if not trades_raw or not equity_raw:
                return

            config_raw = parsed.get("strategyConfig", {})
            metrics_raw = parsed.get("metrics", [])
            metrics_dict = {
                m["label"]: m["value"]
                for m in metrics_raw
                if "label" in m and "value" in m
            }

            def _parse_metric(label: str, default: float = 0.0) -> float:
                val = metrics_dict.get(label, default)
                if isinstance(val, str):
                    val = (
                        val.replace("%", "")
                        .replace("+", "")
                        .replace("∞", "999")
                        .strip()
                    )
                    try:
                        return float(val)
                    except ValueError:
                        return default
                return float(val)

            universe_str = config_raw.get("universe", "")
            universe = (
                universe_str.split(": ")[-1].split(", ")
                if ": " in universe_str
                else [universe_str]
            )

            result = BacktestResult(
                config=StrategyConfig(
                    universe=universe,
                    start_date=datetime.date.fromisoformat(
                        config_raw.get("startDate", "2020-01-01")
                    ),
                    end_date=datetime.date.fromisoformat(
                        config_raw.get("endDate", "2020-12-31")
                    ),
                    entry_rule=config_raw.get("entryRule", ""),
                    exit_rule=config_raw.get("exitRule", ""),
                    max_positions=config_raw.get("maxPositions", 10),
                    trading_fee_pct=config_raw.get("tradingFeePct", 0.001),
                ),
                equity_curve=[
                    TimeSeriesPoint(
                        date=datetime.date.fromisoformat(p["label"]),
                        value=p["value"],
                    )
                    for p in equity_raw
                ],
                drawdown_series=[
                    TimeSeriesPoint(
                        date=datetime.date.fromisoformat(p["label"]),
                        value=p["value"],
                    )
                    for p in parsed.get("drawdownSeries", [])
                ],
                trades=[
                    Trade(
                        symbol=t["symbol"],
                        side=Side(t["side"]),
                        entry_date=datetime.date.fromisoformat(t["entryDate"]),
                        exit_date=datetime.date.fromisoformat(t["exitDate"]),
                        entry_price=t.get("entryPrice", 0),
                        exit_price=t.get("exitPrice", 0),
                        pnl_pct=t["pnlPct"],
                        holding_days=t.get("holdingDays", 0),
                    )
                    for t in trades_raw
                ],
                metrics=BacktestMetrics(
                    total_return_pct=_parse_metric("Total Return"),
                    cagr_pct=_parse_metric("CAGR"),
                    max_drawdown_pct=_parse_metric("Max Drawdown"),
                    sharpe_ratio=_parse_metric("Sharpe Ratio"),
                    sortino_ratio=_parse_metric("Sortino Ratio"),
                    calmar_ratio=_parse_metric("Calmar Ratio"),
                    win_rate_pct=_parse_metric("Win Rate"),
                    profit_factor=_parse_metric("Profit Factor"),
                    num_trades=int(_parse_metric("Trades")),
                    avg_holding_days=_parse_metric("Avg Holding"),
                ),
            )

            q = DataQueryWrapper()
            price_data = q.get_bars(
                result.config.universe[:20],
                result.config.start_date.isoformat(),
                result.config.end_date.isoformat(),
            )

            store = AnalysisStore()
            store.seed_from_backtest(result, price_data)
            run_core_analysis_pipeline(store)

            if self._current_session is not None:
                self._current_session.state.analysis_store = store
                logger.info(
                    "Post-backtest pipeline complete: %d artifacts in store",
                    len(store.list_artifacts()),
                )

        except Exception:
            logger.exception("Post-backtest analysis pipeline failed")

    def _chat_post_backtest_analysis(
        self,
        session: Session,
        message: str,
        intent: ArtifactType,
    ) -> ChatResult:
        """Sync post-backtest analysis via the multi-agent pipeline."""
        store: AnalysisStore = session.state.analysis_store
        notebook = NotebookManager()
        pipeline = AnalysisPipelineOrchestrator(
            llm=self.llm,
            store=store,
            user_message=message,
            notebook=notebook,
        )

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            with concurrent.futures.ThreadPoolExecutor() as pool:
                narrative = pool.submit(asyncio.run, pipeline.run()).result()
        else:
            narrative = asyncio.run(pipeline.run())

        payload = pipeline.build_payload()
        artifact = ArtifactData(
            type=ArtifactType.POST_BACKTEST_ANALYSIS,
            payload=payload,
        )

        session.history.add_user_message(message)
        session.history.add_ai_message(narrative)
        return ChatResult(message=narrative, intent=intent, data=artifact)

    async def _run_post_backtest_analysis(
        self,
        messages: list[dict[str, Any]],
        session: Session,
        message: str,
    ) -> AsyncGenerator[StreamEvent, None]:
        """Streaming post-backtest analysis via the multi-agent pipeline.

        Uses an asyncio.Queue so timeline events stream to the frontend
        in real-time as each pipeline stage runs, rather than batching
        them all until the end.
        """
        store: AnalysisStore = session.state.analysis_store
        notebook = NotebookManager()

        queue: asyncio.Queue[StreamEvent | None] = asyncio.Queue()

        async def on_event(event_type: StreamEventType, payload: str) -> None:
            await queue.put(StreamEvent(type=event_type, payload=payload))

        pipeline = AnalysisPipelineOrchestrator(
            llm=self.llm,
            store=store,
            user_message=message,
            notebook=notebook,
            on_event=on_event,
        )

        async def run_pipeline() -> str:
            try:
                return await pipeline.run()
            finally:
                await queue.put(None)

        task = asyncio.create_task(run_pipeline())

        while True:
            event = await queue.get()
            if event is None:
                break
            yield event

        narrative = await task

        payload = pipeline.build_payload()
        artifact = ArtifactData(
            type=ArtifactType.POST_BACKTEST_ANALYSIS,
            payload=payload,
        )

        session.history.add_user_message(message)
        session.history.add_ai_message(narrative)

        yield StreamEvent(
            type=StreamEventType.ARTIFACT,
            payload=artifact.model_dump_json(),
        )
        yield StreamEvent(type=StreamEventType.DONE, payload=narrative)

    # ------------------------------------------------------------------

    def _get_session(self, session_id: str) -> Session:
        if session_id not in self._sessions:
            self._sessions[session_id] = Session()
        return self._sessions[session_id]
