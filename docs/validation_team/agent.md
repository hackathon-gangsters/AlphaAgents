# Validation Team agent

This document records the implemented behavior of `alpha_agents/agent/`. The agent is a manual tool-calling loop around `ChatOpenAI`, configured from `alpha_agents.config` for the Gemini endpoint/model.

## Entry points and session scope

`ValidationTeamAgent` exposes:

- `chat(session_id, message)` for a complete non-streaming turn;
- `chat_stream(session_id, message)` for `StreamEvent` values consumed by `/api/chat/ws`.

Sessions live in the agent's `_sessions` dictionary. `_get_session` creates a `Session` on first use. There is no persistence, expiration, locking, or authentication in this implementation. The API constructs one shared agent instance per process, so session state is process-local and concurrent-use semantics are not defined. **TODO:** establish lifecycle, tenancy, and concurrency requirements before treating session IDs as durable or secure identifiers.

## Turn lifecycle

For both entry points the normal path is:

1. Resolve the session and set it as `_current_session`.
2. Summarize older history when the message count exceeds 7.
3. Classify the incoming message using the classifier prompt plus up to six recent historical messages.
4. Redirect intents that lack prerequisite session state.
5. Build an intent-specific system prompt, append active session context, retained history, and the new user message.
6. Call the model with all registered tool schemas and execute returned tool calls until it emits a final response or reaches 15 iterations.
7. Strip `<think>...</think>` text, record the user/assistant messages, and return or stream any captured artifact.

Synchronous calls use `invoke_with_rate_limit`; streaming calls use async equivalents. Both retry transient connection-like errors up to three attempts, with a 10-second wait between retries. Streaming retries only before it has yielded a chunk; later stream errors are surfaced as an `error` event.

## Intents and prerequisite redirects

The classifier returns one of these values:

| Intent                   | Implemented role                                        |
| ------------------------ | ------------------------------------------------------- |
| `data_exploration`       | Historical price/return/volatility exploration.         |
| `strategy_plan`          | Strategy design and code planning.                      |
| `backtest`               | Execute an existing strategy.                           |
| `advisor`                | Advisory discussion, optionally with data tools.        |
| `post_backtest_analysis` | Analysis-pipeline workflow over saved backtest results. |
| `general`                | General or discovery requests.                          |

Intent classification failure defaults to `general`. Before the main loop:

- `backtest` becomes `strategy_plan` if no `last_strategy_config` exists.
- `post_backtest_analysis` becomes `backtest` if a strategy exists but there is no `analysis_store`.
- `post_backtest_analysis` becomes `strategy_plan` if neither prerequisite exists.

Thus the emitted/returned intent reflects the redirected intent, not necessarily the model classifier's original result.

## Model/tool loop

The agent supplies schemas for every tool registered in `alpha_agents.tools.ALL_TOOLS`. It accepts either native structured tool calls or the model's text form:

```text
FN_CALL=True
tool_name(key="value")
```

It also maps positional tool names such as `func0` to the corresponding registered tool based on current registration order. Tool arguments must be literal-evaluable keyword arguments in the text form. Before a `run_backtest`, omitted `generated_code`, `entry_rule`, and `exit_rule` are filled from `last_strategy_config` when available.

Tool execution errors are converted to a JSON string containing an `error` key and fed back to the model; they are not automatically raised from the loop. Each tool call generates request/response timeline entries. In streamed mode it also emits `tool_start` and `tool_end` events.

For `data_exploration`, a final model response without a captured `get_price_summary` artifact is not accepted: the agent adds an instruction requiring that tool and continues the loop. This applies until the 15-iteration cap.

## Artifact capture and history

The agent captures an artifact only for these intent/tool pairs:

| Intent             | Tool                | Artifact type      |
| ------------------ | ------------------- | ------------------ |
| `data_exploration` | `get_price_summary` | `data_exploration` |
| `strategy_plan`    | `plan_strategy`     | `strategy_plan`    |
| `backtest`         | `run_backtest`      | `backtest`         |

Captured artifacts receive a `validationTimeline` whose first entry is `Classify User Intent`, followed by tool and final-analysis entries. In non-streaming calls, if a final model response contains JSON with a `message` field, that field becomes the returned narrative; otherwise the final text is returned as-is.

`Session.record_artifact` retains compact state for strategy plans, backtests, and explorations. The session prompt includes that active state and an index of up to 30 artifact labels; the index stores labels/types only, not payloads. **TODO:** `recall_artifact` is described in `SessionState` comments but no corresponding tool or payload store is implemented in this folder.

When history has more than seven messages, all but the six most recent messages are incrementally summarized with the model and recorded in `conversation_summary`. Failed summarization is logged and skipped. The generated system prompt includes this summary and only history after `summary_cursor`.

## Backtest-to-analysis handoff

After an agent-driven `run_backtest` tool result is captured, `_run_post_backtest_pipeline` best-effort reconstructs a `BacktestResult`, fetches bars for up to 20 universe symbols, seeds an `AnalysisStore`, and runs deterministic core analysis. On success it saves that store in the current session. Any failure is logged and does not fail the chat/backtest turn.

`post_backtest_analysis` bypasses the normal model/tool loop. It runs `AnalysisPipelineOrchestrator` with the session's saved store and a fresh `NotebookManager`, then returns an artifact of type `post_backtest_analysis`. In the streaming path, pipeline events are forwarded in real time, then `artifact` and `done` are emitted. The HTTP `/api/run-analysis` route invokes the same pipeline directly.

See [analysis.md](analysis.md) for the pipeline/store contract. **TODO:** clarify whether this automatic analysis should be required: the agent redirect checks only that a store is present, while store generation failures are intentionally non-fatal.

## Timeline and stream behavior

`TimelineRecorder` stores `{label, content}` pairs. Labels are specialized for several tools (`Discover Available Filters`, `Resolve Matching Symbols`, `Retrieve Price Summary`, `Run Backtest`, and selected analysis tools); unknown tools use `Execute Tool Step`.

The stream event wire format is documented in [api.md](api.md). Ordinary streamed agent turns emit an `intent`, a classification timeline event, zero or more model/tool events, and normally a terminal `done`. Post-backtest streams can also forward `stage_start`, `stage_end`, and `thinking` from the analysis pipeline.

## Limits and open questions

- The iteration limit is 15; at that limit the fallback is the latest message content rather than a generated recovery response.
- `artifact_index` is bounded at 30 entries, but conversational history itself is only compacted, not bounded or persisted.
- Tool availability is global rather than intent-specific; intent prompts guide selection but code does not enforce a per-intent allowlist.
- `analysis_store` is typed as `Any` in session state. Its contents are in-memory Python objects and cannot be reconstructed after process restart.
