# Frontend Workflow Prototype

**Status: competition frontend prototype.** This document describes the local
`/demo` experience in `frontend/`. It intentionally uses deterministic NVDA
fixture data and makes no runtime or legacy backend request. The prototype is a
design and interaction target for later `agent_runtime` wiring, not evidence
that the complete Analyst-to-Research handoff is implemented today.

## Goal

Give a judge or user one clear answer to: *what is the system doing right now,
and why did it reach this result?* The interface starts as a single research
prompt. After submission, it becomes a fixed split-screen workflow inspector:

```text
Landing
┌──────────────────────────────────────────────────────────┐
│ Alpha Agents                                              │
│                                                          │
│ Run a research campaign                                  │
│ [ Is NVDA's AI-driven growth durable enough ...       ]  │
│                                                          │
│ [ Start workflow ]                                       │
└──────────────────────────────────────────────────────────┘

Run inspector
┌──────────────── Workflow ───────────────┬──── Details ──┐
│ User idea                               │ Selected node │
│   ↓                                     │ Raw activity  │
│ Analyst Team                            │ Tools         │
│ [Planner]                               │ Output        │
│ [News] [Macro] [Fundamental]            │ Evidence      │
│ [Market] [Sentiment]                    │               │
│   ↓                                     │               │
│ Research → Validation → Result          │               │
└─────────────────────────────────────────┴───────────────┘
```

The submitted prompt becomes contextual header text. The MVP has no follow-up
chat, session history, workflow editor, graph canvas, or backend persistence.

## Prototype Workflow

```mermaid
flowchart TB
    U[User research idea] --> P[Research Planner]

    subgraph AT[Analyst Team]
        direction TB
        P --> N[News Analyst] & M[Macro Analyst] & F[Fundamental Analyst] & K[Market Analyst] & S[Sentiment Analyst]
    end

    N & M & F & K & S --> E[(Evidence bundle)]

    subgraph RT[Research Team]
        direction TB
        T[Thesis Researcher] --> R[Strategy Researcher] --> PF[[Deterministic preflight]] --> D[[Discovery backtests]] --> SS[Strategy Selector]
    end

    E --> T

    subgraph VT[Validation Team — one family baseline in the fixture]
        direction TB
        V[[Validation Experiment]] --> PI[Performance Investigator] & RI[Risk Investigator] & RBI[Robustness Investigator]
        PI & RI & RBI --> VA[Verdict Agent]
    end

    SS --> V --> CS[[Deterministic campaign summary]] --> CR[Research campaign result]
```

The fixture advances through this workflow in roughly twelve seconds. Analyst
events overlap from seconds one to four; Validation investigators overlap from
seconds eight to ten. Every event has an explicit actor ID, so the detail pane
shows only the raw mock activity belonging to the clicked node.

## Design Rules

### Keep the workflow fixed

The left pane is a readable vertical diagram, not a graph editor. Analyst cards
use a two-column grid and Validation investigators a three-column grid. CSS
connector lines are sufficient for this known topology. Zooming, panning,
automatic layout, and arbitrary workflow definitions are deliberately deferred.

### Prefer live state over decoration

Each node shows its kind, status, latest event, tool count, duration, and any
warning. The diagram progressively reveals a node only when it receives its
first fixture event; unreached nodes and their future team sections remain
hidden. Cards support `pending`, `running`, `completed`, and `failed` states;
the legend also reserves yellow for warnings. Clicking a card locks selection
until Replay, so live playback does not interrupt inspection. Without manual
selection, the right pane follows the newest active node and ends on the result.

### Keep the right pane literal

The detail pane is one scrollable view, in this order:

1. Responsibility, current status, duration, and result summary.
2. Exact fixture events, including thought, text, tool call, tool result, and
   warning entries.
3. A compact tool ledger with input and result.
4. A completed output artifact where one exists.

The fixture supports text, metrics, tables, Python code, and a single ECharts
line chart. It uses sample data only.

### Use a restrained Material-light surface

The demo uses white cards over `#f8f9fa`, dark text `#202124`, and borders
`#dadce0`. Google blue `#1a73e8` indicates selection and activity; green
`#188038` completion; yellow `#f9ab00` warning; and red `#d93025` failure.
There are no bespoke fonts, image assets, or new dependencies.

Desktop is the primary experience. Below 900px, a Workflow/Details switcher
replaces the split view rather than squeezing both panes together.

## Local Fixture Contract

The implementation stays deliberately small. A fixed node definition and a
timestamped event list are the only data source:

```ts
WorkflowNode: {
  id, label, team, description, kind,
  resultSummary?, artifact?
}

WorkflowEvent: {
  atMs, actorId,
  kind: 'stage_start' | 'stage_complete' | 'stage_failed'
      | 'thought' | 'text' | 'tool_call' | 'tool_result' | 'warning',
  text, name?, toolCallId?
}
```

Local React reducer state folds those events into each node's status, raw event
history, tool ledger, and warnings. Starting or replaying the demo resets that
state and cancels its prior timers. The page uses neither Zustand nor API
clients; later backend integration should replace only the event producer and
preserve the UI-facing actor/event shape.

## Current Runtime Boundary

The five Analyst cards intentionally represent the desired competition
organization. They do **not** map one-to-one to the current runtime yet:

- `agent_runtime` currently registers Market, Fundamental, and combined
  News/Sentiment roles; Macro and separate News/Sentiment roles are target work.
- The durable Analyst workflow currently returns narrative `analyst_text`.
- Typed Research jobs require an already-built `ResearchTeamInput`; the automatic
  Analyst-to-Research handoff remains target architecture.

When backend work begins, it must provide actor-correct lifecycle, thought,
text, and tool events, plus a typed dated-evidence handoff. The frontend should
then use an adapter from those events into the same local node state. This
prototype does not implement that adapter or alter runtime contracts.

## Files and Non-goals

The feature is isolated under `frontend/src/features/workflow-demo/` and is
available at `/demo`; existing `/` and `/admin/*` routes remain unchanged. The
NVDA prompt is prefilled and editable, but edits only change the displayed
question—the sample evidence remains deterministic NVDA fixture data.

Out of scope for this competition slice: backend wiring, Analyst evidence
redesign, authentication, persistence, multiple validation candidate visualization,
follow-up chat, workflow editing, interactive graph navigation, and production
trace-redaction policy.
