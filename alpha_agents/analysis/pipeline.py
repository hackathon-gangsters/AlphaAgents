"""Stage-based analysis pipeline orchestrator.

Pure-code orchestrator (no LLM for sequencing) that drives focused
LLM agents through a while-loop of named stages.  The narrative stage
can identify data gaps and rewind the pipeline for one retry.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from alpha_agents.agent.utils import parse_fn_call, strip_think_tags
from alpha_agents.analysis.agent_prompts import (
    CHART_AGENT_PROMPT,
    DATA_AGENT_PROMPT,
    REPORT_CONFLICT_PROMPT,
    REPORT_NARRATIVE_PROMPT,
    REPORT_OUTLINE_PROMPT,
)
from alpha_agents.analysis.notebook import NotebookManager
from alpha_agents.analysis.prompts import build_tool_descriptions
from alpha_agents.analysis.report import (
    build_analysis_notebook_payload,
    populate_notebook_from_pipeline,
)
from alpha_agents.analysis.store import AnalysisStore
from alpha_agents.api.schemas import StreamEventType
from alpha_agents.tools.analysis_tools import build_analysis_tools
from alpha_agents.tools.data_tools import (
    get_available_filters,
    get_price_summary,
    get_symbols,
)

logger = logging.getLogger(__name__)

EventCallback = Callable[[StreamEventType, str], Awaitable[None]]

MAX_DATA_ITERATIONS = 6
MAX_CHART_ITERATIONS = 4


async def _noop_event(event_type: StreamEventType, payload: str) -> None:
    pass


def _build_tool_schemas(tools: list) -> list[dict]:
    schemas = []
    for t in tools:
        input_schema = t.get_input_schema().model_json_schema()
        input_schema.pop("title", None)
        input_schema.pop("description", None)
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": input_schema,
                },
            }
        )
    return schemas


def _invoke_tool(tool_map: dict[str, Any], func_name: str, func_args: dict) -> str:
    tool_fn = tool_map.get(func_name)
    if tool_fn is None:
        return json.dumps({"error": f"Unknown tool: {func_name}"})
    try:
        result = tool_fn.invoke(func_args)
        return result if isinstance(result, str) else json.dumps(result)
    except Exception as exc:
        logger.warning("Tool %s failed: %s", func_name, exc)
        return json.dumps(
            {
                "error": f"Tool call failed: {type(exc).__name__}: {exc}",
                "hint": "Check your arguments and try again.",
            }
        )


def _record_tool_block(
    notebook: NotebookManager,
    store: AnalysisStore,
    func_name: str,
    raw_result: str,
) -> None:
    try:
        parsed = json.loads(raw_result) if isinstance(raw_result, str) else raw_result
    except (json.JSONDecodeError, TypeError):
        return
    if not isinstance(parsed, dict) or "error" in parsed:
        return

    kind = parsed.get("kind")
    if kind == "table":
        notebook.add_table(
            title=parsed.get("output_name", "Computed Table"),
            data_ref=parsed.get("output_name", ""),
            columns=parsed.get("columns", []),
            preview_rows=parsed.get("head", []),
        )
    elif kind == "metric":
        notebook.add_metric(
            title=parsed.get("output_name", "Computed Metric"),
            label=parsed.get("output_name", ""),
            value=parsed.get("value", ""),
        )
    elif kind == "metrics":
        for k, v in parsed.get("values", {}).items():
            notebook.add_metric(title=k, label=k, value=v)
    elif func_name == "plot":
        chart_ref = parsed.get("chart_ref", "")
        chart_spec: dict[str, Any] = {"chartType": parsed.get("chartType", "line")}
        full_spec = store.get_chart(chart_ref)
        if full_spec is not None:
            chart_spec = full_spec
        notebook.add_chart(
            title=parsed.get("title", "Chart"),
            data_ref=chart_ref,
            chart_spec=chart_spec,
        )


class AnalysisPipelineOrchestrator:
    """Pure-code orchestrator that sequences focused LLM agents.

    Stages are processed via a while-loop.  The narrative stage can
    identify data gaps and rewind the pipeline to the data stage
    for one retry.
    """

    STAGES = [
        ("data", "_step_data"),
        ("outline", "_step_report_outline"),
        ("conflicts", "_step_report_conflicts"),
        ("narrative", "_step_report_narrative"),
        ("chart", "_step_chart"),
        ("compile", "_step_compile"),
    ]

    def __init__(
        self,
        llm: Any,
        store: AnalysisStore,
        user_message: str,
        notebook: NotebookManager,
        on_event: EventCallback | None = None,
    ) -> None:
        self.llm = llm
        self.store = store
        self.user_message = user_message
        self.notebook = notebook
        self.on_event = on_event or _noop_event

        self.retries = 0
        self.max_retries = 1
        self.data_focus: list[str] | None = None

        self.outline: dict | None = None
        self.conflicts: list[dict] | None = None
        self.sections: list[dict] | None = None
        self.chart_requests: list[dict] = []
        self._charts_before_narrative: set[str] = set()

        self._prev_outline: dict | None = None
        self._prev_conflicts: list[dict] | None = None
        self._prev_sections: list[dict] | None = None

    STAGE_LABELS: dict[str, str] = {
        "data": "Data Collection",
        "outline": "Report Outline",
        "conflicts": "Conflict Detection",
        "narrative": "Report Narrative",
        "chart": "Chart Generation",
        "compile": "Compile Report",
    }

    async def run(self) -> str:
        """Execute the full pipeline and return the narrative text."""
        populate_notebook_from_pipeline(self.store, self.notebook)

        total = len(self.STAGES)
        stage_idx = 0

        await self.on_event(
            StreamEventType.TIMELINE,
            json.dumps(
                {
                    "label": "Start Analysis Pipeline",
                    "content": f"{total} stages, pass {self.retries + 1}",
                }
            ),
        )

        while stage_idx < total:
            name, method_name = self.STAGES[stage_idx]

            await self.on_event(
                StreamEventType.STAGE_START,
                json.dumps(
                    {
                        "stage": name,
                        "label": self.STAGE_LABELS.get(name, name),
                        "index": stage_idx,
                        "total": total,
                    }
                ),
            )

            try:
                result = await getattr(self, method_name)()
            except Exception:
                logger.exception("Pipeline stage %s failed", name)
                await self.on_event(
                    StreamEventType.STAGE_END,
                    json.dumps({"stage": name, "status": "failed"}),
                )
                stage_idx += 1
                continue

            if name == "narrative" and isinstance(result, dict):
                gaps = result.get("gaps", [])
                if gaps and self.retries < self.max_retries:
                    self.retries += 1
                    self.data_focus = gaps
                    self._prev_outline = self.outline
                    self._prev_conflicts = self.conflicts
                    self._prev_sections = self.sections
                    await self.on_event(
                        StreamEventType.STAGE_END,
                        json.dumps(
                            {
                                "stage": name,
                                "status": "rewind",
                                "gaps": gaps,
                            }
                        ),
                    )
                    stage_idx = 0
                    continue

            output = self._build_stage_output(name)
            await self.on_event(
                StreamEventType.STAGE_END,
                json.dumps({"stage": name, "status": "complete", "output": output}),
            )
            stage_idx += 1

        return "\n\n".join(s.get("text", "") for s in (self.sections or []))

    # ------------------------------------------------------------------
    # Stage: Data Agent
    # ------------------------------------------------------------------

    async def _step_data(self) -> None:
        analysis_tools = build_analysis_tools(self.store)
        all_tools = list(analysis_tools) + [
            get_available_filters,
            get_symbols,
            get_price_summary,
        ]
        # Only give data tools (no plot)
        data_tools = [t for t in all_tools if t.name != "plot"]
        tool_map = {t.name: t for t in data_tools}
        tool_schemas = _build_tool_schemas(data_tools)

        focus_hint = ""
        if self.data_focus:
            focus_hint = (
                "\n\n## Focus (from previous pass)\nThe report needs these specific data points:\n"
                + "\n".join(f"- {g}" for g in self.data_focus)
            )

        prompt = DATA_AGENT_PROMPT.format(
            artifact_summaries=json.dumps(
                self.store.get_all_artifact_summaries(), indent=2, default=str
            ),
            tool_descriptions=build_tool_descriptions(data_tools),
            user_question=self.user_message + focus_hint,
        )

        await self._run_agentic_loop(
            prompt, tool_map, tool_schemas, MAX_DATA_ITERATIONS
        )

    # ------------------------------------------------------------------
    # Stage: Chart Agent (runs after narrative)
    # ------------------------------------------------------------------

    def _filter_chart_requests(self) -> list[dict]:
        """Validate and filter chart requests against the store.

        Drops requests where:
        - data_ref is missing or empty
        - data_ref doesn't exist as a table in the store
        - a chart already exists whose data_ref matches the request
        """
        existing_tables = set(self.store.list_tables())
        existing_chart_data_refs: set[str] = set()
        for chart_name in self.store.list_charts():
            spec = self.store.get_chart(chart_name)
            if spec:
                ref = spec.get("data_ref") or chart_name
                existing_chart_data_refs.add(ref)

        valid: list[dict] = []
        for req in self.chart_requests:
            data_ref = req.get("data_ref", "")
            if not data_ref:
                logger.debug("Chart request dropped: no data_ref — %s", req)
                continue
            if data_ref in existing_chart_data_refs:
                logger.debug("Chart request skipped (chart exists): %s", data_ref)
                continue
            if data_ref not in existing_tables:
                logger.debug(
                    "Chart request kept (data needs computation): %s", data_ref
                )
            valid.append(req)
        return valid

    async def _step_chart(self) -> None:
        if not self.chart_requests:
            logger.info("No chart requests from narrative — skipping chart stage")
            return

        pending = self._filter_chart_requests()
        if not pending:
            logger.info("All chart requests already satisfied — skipping chart agent")
            return

        analysis_tools = build_analysis_tools(self.store)
        chart_tools = [
            t
            for t in analysis_tools
            if t.name in ("get_schema", "execute_python_code", "plot")
        ]
        tool_map = {t.name: t for t in chart_tools}
        tool_schemas = _build_tool_schemas(chart_tools)

        existing_charts = self.store.list_charts()
        prompt = CHART_AGENT_PROMPT.format(
            chart_requests=json.dumps(
                [
                    {"data_ref": r.get("data_ref", ""), "title": r.get("title", "")}
                    for r in pending
                ],
                indent=2,
            ),
            store_schema=json.dumps(self.store.schema(), indent=2, default=str),
            existing_charts=json.dumps(existing_charts) if existing_charts else "None",
            tool_descriptions=build_tool_descriptions(chart_tools),
        )

        await self._run_agentic_loop(
            prompt, tool_map, tool_schemas, MAX_CHART_ITERATIONS
        )

    # ------------------------------------------------------------------
    # Stage: Report Outline
    # ------------------------------------------------------------------

    async def _step_report_outline(self) -> dict | None:
        prompt = REPORT_OUTLINE_PROMPT.format(
            artifact_summaries=json.dumps(
                self.store.get_all_artifact_summaries(), indent=2, default=str
            ),
            table_list=json.dumps(self.store.list_tables()),
            user_question=self.user_message,
        )

        if self._prev_outline:
            prompt += (
                "\n\n## Previous Attempt\n"
                "A previous outline was generated but the narrative found data gaps: "
                f"{json.dumps(self.data_focus or [])}.\n"
                f"Previous outline:\n{json.dumps(self._prev_outline, indent=2, default=str)}\n\n"
                "New data has been collected to address the gaps. "
                "Refine the outline — incorporate any newly available tables "
                "and avoid sections that rely on missing data."
            )

        response = await self._single_llm_call(prompt)
        self.outline = self._parse_json(response)
        return self.outline

    # ------------------------------------------------------------------
    # Stage: Conflict Detection
    # ------------------------------------------------------------------

    async def _step_report_conflicts(self) -> list[dict] | None:
        artifact_details = json.dumps(
            self.store.get_all_artifact_summaries(), indent=2, default=str
        )

        prompt = REPORT_CONFLICT_PROMPT.format(
            report_outline=json.dumps(self.outline or {}, indent=2),
            artifact_details=artifact_details,
        )

        if self._prev_conflicts:
            prompt += (
                "\n\n## Previous Conflicts\n"
                "These conflicts were detected in the previous pass:\n"
                f"{json.dumps(self._prev_conflicts, indent=2, default=str)}\n\n"
                "New data has been collected. Re-evaluate whether these conflicts "
                "still hold and check for any new ones."
            )

        response = await self._single_llm_call(prompt)
        parsed = self._parse_json(response)
        self.conflicts = parsed.get("conflicts_found", []) if parsed else []
        return self.conflicts

    # ------------------------------------------------------------------
    # Stage: Report Narrative
    # ------------------------------------------------------------------

    async def _step_report_narrative(self) -> dict | None:
        valid_refs = self.store.list_tables()
        self._charts_before_narrative = set(self.store.list_charts())

        prompt = REPORT_NARRATIVE_PROMPT.format(
            report_outline=json.dumps(self.outline or {}, indent=2),
            artifact_summaries=json.dumps(
                self.store.get_all_artifact_summaries(), indent=2, default=str
            ),
            conflicts=json.dumps(self.conflicts or [], indent=2),
            metrics=json.dumps(self.store.list_metrics(), default=str),
            valid_refs=json.dumps(valid_refs),
            user_question=self.user_message,
        )

        if self._prev_sections:
            prev_titles = [s.get("title", "") for s in self._prev_sections]
            prompt += (
                "\n\n## Previous Attempt\n"
                "A previous narrative was generated but identified these data gaps: "
                f"{json.dumps(self.data_focus or [])}.\n"
                f"Previous sections: {json.dumps(prev_titles)}\n\n"
                "New data has been collected to fill the gaps. "
                "Write an improved narrative that addresses the gaps. "
                "Do NOT repeat the same gaps — the data should now be available."
            )

        response = await self._single_llm_call(prompt)
        parsed = self._parse_json(response)

        if parsed and "sections" in parsed:
            self.sections = parsed["sections"]
            valid_set = set(valid_refs)
            all_chart_requests: list[dict] = []
            for section in self.sections:
                raw = section.get("refs")
                if isinstance(raw, list):
                    filtered = [r for r in raw if r in valid_set]
                    if len(filtered) < len(raw):
                        dropped = set(raw) - valid_set
                        logger.warning(
                            "Narrative refs dropped (not in store): %s", dropped
                        )
                    section["refs"] = filtered
                reqs = section.get("chart_requests")
                if isinstance(reqs, list):
                    for req in reqs:
                        if isinstance(req, dict):
                            req["_section_title"] = section.get("title", "")
                            all_chart_requests.append(req)
            self.chart_requests = all_chart_requests
            return parsed

        if response:
            self.sections = [{"title": "Analysis", "text": strip_think_tags(response)}]

        return None

    # ------------------------------------------------------------------
    # Stage: Compile (inject charts into report sections)
    # ------------------------------------------------------------------

    async def _step_compile(self) -> None:
        if not self.sections:
            return

        new_charts = set(self.store.list_charts()) - self._charts_before_narrative

        if new_charts:
            chart_to_section: dict[str, str] = {}
            for req in self.chart_requests:
                section_title = req.get("_section_title", "")
                for chart_name in new_charts:
                    spec = self.store.get_chart(chart_name)
                    if spec is None:
                        continue
                    req_ref = req.get("data_ref", "")
                    req_title = req.get("title", "").lower()
                    chart_title = spec.get("title", "").lower()
                    if req_ref and req_ref in (spec.get("data_ref") or chart_name):
                        chart_to_section.setdefault(chart_name, section_title)
                    elif req_title and req_title in chart_title:
                        chart_to_section.setdefault(chart_name, section_title)

            for section in self.sections:
                title = section.get("title", "")
                refs = section.get("refs", [])
                if not isinstance(refs, list):
                    refs = []
                for chart_name, sec_title in chart_to_section.items():
                    if sec_title == title and chart_name not in refs:
                        refs.append(chart_name)
                section["refs"] = refs

            unmatched = new_charts - set(chart_to_section.keys())
            if unmatched:
                first_refs = self.sections[0].get("refs", [])
                if not isinstance(first_refs, list):
                    first_refs = []
                for chart_name in unmatched:
                    if chart_name not in first_refs:
                        first_refs.append(chart_name)
                self.sections[0]["refs"] = first_refs

        for section in self.sections:
            self.notebook.add_text(
                section.get("title", ""),
                section.get("text", ""),
                section.get("refs") if isinstance(section.get("refs"), list) else None,
            )

        for chart_name in new_charts:
            spec = self.store.get_chart(chart_name)
            if spec is not None:
                self.notebook.add_chart(
                    title=spec.get("title", chart_name),
                    data_ref=chart_name,
                    chart_spec=spec,
                )

    def build_payload(self) -> dict[str, Any]:
        """Build the final analysis_notebook artifact payload."""
        return build_analysis_notebook_payload(
            self.store, self.notebook, narrative=None
        )

    def _build_stage_output(self, stage_name: str) -> str:
        """Build a human-readable summary of what a completed stage produced."""
        if stage_name == "data":
            tables = self.store.list_tables()
            metrics = self.store.list_metrics()
            parts = []
            if tables:
                parts.append(f"Tables: {', '.join(tables)}")
            if metrics:
                formatted = [f"  {k}: {v}" for k, v in list(metrics.items())[:15]]
                parts.append("Metrics:\n" + "\n".join(formatted))
                if len(metrics) > 15:
                    parts.append(f"  ... and {len(metrics) - 15} more")
            return "\n".join(parts) if parts else "No data collected"

        if stage_name == "chart":
            charts = self.store.list_charts()
            if charts:
                return f"Charts created: {', '.join(charts)}"
            return "No charts created"

        if stage_name == "outline":
            if self.outline:
                sections = self.outline.get("sections", [])
                if sections:
                    lines = [
                        f"  {i + 1}. {s.get('title', 'Untitled')}"
                        for i, s in enumerate(sections)
                    ]
                    return f"Report outline ({len(sections)} sections):\n" + "\n".join(
                        lines
                    )
                return json.dumps(self.outline, indent=2, default=str)[:1000]
            return "No outline generated"

        if stage_name == "conflicts":
            if self.conflicts:
                lines = [
                    f"  - {c.get('description', c.get('conflict', str(c)))}"
                    for c in self.conflicts[:10]
                ]
                return f"Conflicts found ({len(self.conflicts)}):\n" + "\n".join(lines)
            return "No conflicts detected"

        if stage_name == "narrative":
            if self.sections:
                lines = [
                    f"  {i + 1}. {s.get('title', 'Section')}"
                    for i, s in enumerate(self.sections)
                ]
                chart_note = ""
                if self.chart_requests:
                    chart_note = f"\nChart requests: {len(self.chart_requests)}"
                return (
                    f"Report narrative ({len(self.sections)} sections):\n"
                    + "\n".join(lines)
                    + chart_note
                )
            return "Narrative generated"

        if stage_name == "compile":
            new_charts = set(self.store.list_charts()) - self._charts_before_narrative
            if new_charts:
                return f"Charts injected into report: {', '.join(new_charts)}"
            return "No charts to inject"

        return ""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _run_agentic_loop(
        self,
        system_prompt: str,
        tool_map: dict[str, Any],
        tool_schemas: list[dict],
        max_iterations: int,
    ) -> None:
        from alpha_agents.agent.utils import (
            ainvoke_with_rate_limit,
            astream_with_rate_limit,
        )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": self.user_message},
        ]

        valid_names = set(tool_map.keys())
        emitted_thinking = False

        for _ in range(max_iterations):
            response = None
            streamed_any = False
            try:
                async for chunk in astream_with_rate_limit(
                    self.llm,
                    messages,
                    tools=tool_schemas,
                    tool_choice="auto",
                ):
                    response = chunk if response is None else response + chunk
                    chunk_content = str(chunk.content or "")
                    if not chunk_content:
                        continue
                    if not streamed_any and emitted_thinking:
                        await self.on_event(StreamEventType.THINKING, "\n\n")
                    await self.on_event(StreamEventType.THINKING, chunk_content)
                    streamed_any = True
                    emitted_thinking = True
            except Exception:
                response = await ainvoke_with_rate_limit(
                    self.llm,
                    messages,
                    tools=tool_schemas,
                    tool_choice="auto",
                )

            content = str(response.content or "") if response else ""
            if not streamed_any and content.strip():
                if emitted_thinking:
                    await self.on_event(StreamEventType.THINKING, "\n\n")
                await self.on_event(StreamEventType.THINKING, content.strip())
                emitted_thinking = True

            if response.tool_calls:
                messages.append(
                    {
                        "role": "assistant",
                        "content": content,
                        "tool_calls": response.tool_calls,
                    }
                )
                for tc in response.tool_calls:
                    func_name = tc["name"]
                    func_args = tc.get("args", {})

                    await self.on_event(
                        StreamEventType.TOOL_START,
                        json.dumps(
                            {"tool": func_name, "args": func_args},
                            default=str,
                        ),
                    )

                    raw_result = _invoke_tool(tool_map, func_name, func_args)
                    _record_tool_block(self.notebook, self.store, func_name, raw_result)

                    await self.on_event(
                        StreamEventType.TOOL_END,
                        json.dumps(
                            {"tool": func_name, "summary": str(raw_result)[:2000]}
                        ),
                    )

                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": raw_result,
                        }
                    )
                continue

            parsed = parse_fn_call(content, valid_names=valid_names)
            if parsed:
                func_name, func_args = parsed

                await self.on_event(
                    StreamEventType.TOOL_START,
                    json.dumps(
                        {"tool": func_name, "args": func_args},
                        default=str,
                    ),
                )

                raw_result = _invoke_tool(tool_map, func_name, func_args)
                _record_tool_block(self.notebook, self.store, func_name, raw_result)

                await self.on_event(
                    StreamEventType.TOOL_END,
                    json.dumps({"tool": func_name, "summary": str(raw_result)[:2000]}),
                )

                messages.append({"role": "assistant", "content": content})
                messages.append(
                    {
                        "role": "user",
                        "content": f"Tool result for {func_name}: {raw_result}",
                    }
                )
                continue

            break

    async def _single_llm_call(self, prompt: str) -> str:
        from alpha_agents.agent.utils import (
            ainvoke_with_rate_limit,
            astream_with_rate_limit,
        )

        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": self.user_message},
        ]
        response = None
        streamed_any = False
        try:
            async for chunk in astream_with_rate_limit(self.llm, messages):
                response = chunk if response is None else response + chunk
                chunk_content = str(chunk.content or "")
                if not chunk_content:
                    continue
                await self.on_event(StreamEventType.THINKING, chunk_content)
                streamed_any = True
        except Exception:
            response = await ainvoke_with_rate_limit(self.llm, messages)

        text = strip_think_tags(str(response.content or ""))
        if not streamed_any and text.strip():
            await self.on_event(StreamEventType.THINKING, text[:500])
        return text

    @staticmethod
    def _parse_json(text: str) -> dict | None:
        text = text.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            lines = [line for line in lines if not line.strip().startswith("```")]
            text = "\n".join(lines)
        try:
            return json.loads(text)
        except (json.JSONDecodeError, ValueError):
            import re

            match = re.search(r"\{[\s\S]*\}", text)
            if match:
                try:
                    return json.loads(match.group())
                except (json.JSONDecodeError, ValueError):
                    pass
        return None
