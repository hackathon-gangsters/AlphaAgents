# Alpha Agents Frontend

Frontend app for the Alpha Agents research workflow.  
The UI is centered on one concept: every successful chat response can create an
"artifact" that becomes navigable state in the workspace.

## What this frontend does

- Renders a 3-panel quant workspace:
  - left: artifact list/history
  - center: active artifact visualization
  - right: chat input and transcript
- Submits prompts through a streaming transport (`WS /api/chat/ws`) for interactive progress
- Includes a non-streaming HTTP helper path (`POST /api/chat`) that is currently not wired as the default chat-submit path
- Converts backend `data.type + payload` into typed UI artifacts
- Supports mock/real HTTP adapters via env toggle for non-streaming contract calls
- Shows live intent/tool/timeline/streamed text in the center `StreamingProgressView` while generation is in progress

## Tech stack

- React 19 + TypeScript + Vite
- Zustand for UI/session state
- ECharts (`echarts-for-react`) for charts
- Tailwind for styling
- React Query + React Router are initialized in providers (minimal usage today)

## Requirements

- Node.js 20+
- npm 10+

## Quick start

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Dev URL: `http://localhost:5173`

## Scripts

- `npm run dev` - start dev server
- `npm run lint` - run ESLint
- `npm run build` - type-check and build
- `npm run preview` - preview production build

## Environment and runtime modes

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Variables:

- `VITE_API_BASE_URL` (default `http://localhost:8000`)
- `VITE_USE_MOCK_API` (`true` or `false`, default `true`)

Recommended modes:

- Streaming chat (current default UI behavior):
  - run backend with `WS /api/chat/ws` available
  - `VITE_USE_MOCK_API=false`
  - `VITE_API_BASE_URL=<running backend URL>`
- Non-streaming contract testing (manual/programmatic use of `sendMessage()`):
  - `VITE_USE_MOCK_API=true` for `mockAdapter`
  - `VITE_USE_MOCK_API=false` for `realAdapter`

## End-to-end data flow (streaming-first)

1. User submits prompt in `RightPanel`.
2. `usePromptSubmission()` calls `sendMessageStream()` in `src/api/contracts.ts`.
3. `sendMessageStream()` ensures `wsClient` is connected to `WS /api/chat/ws`, then sends:
   - `{ type: "chat", session_id, message }`
4. Backend emits stream events (intent, text deltas, timeline, tool lifecycle, artifact, done/error).
5. Zustand store (`src/store/uiStore.ts`) updates live streaming state:
   - `streamingIntent`
   - `streamingText`
   - `streamingTimeline`
   - `streamingToolStatus`
6. `CenterWorkspace` shows `StreamingProgressView` while intent is artifact-oriented
   (`data_exploration`, `strategy_plan`, `backtest`), then returns to artifact rendering.
7. `StreamingProgressView` renders timeline history, current tool status, and streamed text
   inline under the current action step.
8. `RightPanel` does not render incremental stream content; it only shows `Thinking...`
   during processing and appends the final assistant message on completion.
9. On `artifact` events, payloads are normalized and inserted as `ResearchArtifact`s.
10. On `done`, streaming state is finalized and assistant message is appended to chat.
11. On `error` or disconnect, streaming state is finalized and a failure message is shown in chat.

### Non-streaming fallback path

`sendMessage()` still exists in `src/api/contracts.ts` and routes through:

- mock adapter (`src/api/mockAdapter.ts`) when `VITE_USE_MOCK_API=true`
- real adapter (`src/api/realAdapter.ts`) otherwise

It returns a standard `ChatResponse` and maps `data` to artifacts without incremental events.

Important:

- Current chat submissions from `usePromptSubmission()` call `sendMessageStream()` directly.
- There is no automatic runtime fallback from streaming to `sendMessage()` on stream failure.

## Streaming contract (`WS /api/chat/ws`)

Client send frame:

```json
{
  "type": "chat",
  "session_id": "session_abc123",
  "message": "Show US tech stocks from 2010 to 2015"
}
```

Server event frame:

```json
{
  "type": "timeline",
  "payload": "{\"label\":\"Loaded universe\",\"content\":\"120 symbols\"}"
}
```

Supported stream event types (`src/types/api.ts`):

- `intent`
- `timeline`
- `tool_start`
- `tool_end`
- `text_delta`
- `artifact`
- `done`
- `error`

Event handling behavior (`src/api/contracts.ts`):

- `intent` -> `setStreamingIntent(payload)`
- `text_delta` -> `appendStreamingText(payload)`
- `timeline` -> parse JSON as `ValidationTimelineEntry` and append
- `tool_start` -> parse `{ tool }`, clear streaming text, set running status
- `tool_end` -> parse `{ tool }`, set done status
- `artifact` -> parse `ArtifactData`, attach accumulated timeline (`payload.validationTimeline`), add artifact
- `done` -> `finalizeStreaming()`, resolve prompt result with final assistant text
- `error` -> `finalizeStreaming()`, reject with error

`wsClient` reconnection notes (`src/api/wsClient.ts`):

- exponential backoff from 1s to 16s
- disconnect callback is surfaced to `sendMessageStream()` and treated as a request failure
- event handler can be swapped per request with `setHandler()`

## HTTP chat contract (`POST /api/chat`)

Request:

```json
{
  "session_id": "session_abc123",
  "message": "Show US tech stocks from 2010 to 2015"
}
```

Response:

```json
{
  "session_id": "session_abc123",
  "message": "Pulled 120 tech stocks over 1,500 trading days with summary metrics.",
  "data": {
    "type": "data_exploration",
    "payload": {}
  }
}
```

Notes:

- `data` may be `null` (chat-only response, no artifact).
- Frontend transport types include: `data_exploration`, `strategy_plan`, `backtest`, `diagnostics`, `comparison`, `analysis_notebook`, `general`.
- Current backend emits: `data_exploration`, `strategy_plan`, `backtest`, `diagnostics`, `comparison`, `general`.
- `analysis_notebook` is supported by frontend artifact types and mock payloads, but is not currently emitted by the real backend API.
- `general` is intentionally non-artifact in current frontend logic.

## Artifact payload contracts (frontend expectations)

Definitions live in `src/types/artifact.ts`.

- `data_exploration`
  - `metrics[]`, `priceTrend[]`, `returnsDistribution[]`, `volatilitySeries[]`, `topMovers[]`
  - optional `validationTimeline[]` with `{ label, content? }`
- `strategy_plan`
  - `status`, `config`, `generatedCode`, `preview`
  - optional `validationTimeline[]` with `{ label, content? }`
- `backtest`
  - `metrics[]`, `equityCurve[]`, `drawdownSeries[]`, `trades[]`, `strategyConfig`, `explanation[]`
- `diagnostics`
  - `keyDrivers[]`, `pnlByPeriod[]`, `costSensitivity[]`
- `comparison`
  - `summary[]`, `variantMetrics[]`, `equityCurves[]`
- `analysis_notebook`
  - `blocks[]` ordered render blocks
  - each block includes:
    - `id`, `kind`, `title`, `sourceTool`, `createdAt`
    - optional `dataRef`, optional `rationale`
    - `content` (shape depends on `kind`)
  - supported block kinds: `backtest`, `metric`, `table`, `chart`, `text`, `error`
  - for `chart` blocks, include:
    - `content.chartType`: `line | area | bar | histogram | scatter | heatmap | candlestick | boxplot | waterfall | treemap`
    - `content.xKey`, `content.yKey` (optional key mapping for data records)
    - `content.data[]` records used to render the chart

If required fields are missing, the corresponding artifact view can break at runtime.

### `analysis_notebook` example payload

```json
{
  "blocks": [
    {
      "id": "blk_metric_001",
      "kind": "metric",
      "title": "Latest 60d Annualized Volatility",
      "sourceTool": "run_python",
      "createdAt": "2026-02-28T10:02:00Z",
      "content": {
        "label": "Latest 60d Annualized Volatility",
        "value": "21.4%"
      }
    },
    {
      "id": "blk_chart_001",
      "kind": "chart",
      "title": "Rolling Volatility",
      "sourceTool": "plot",
      "createdAt": "2026-02-28T10:04:00Z",
      "content": {
        "chartType": "line",
        "xKey": "label",
        "yKey": "value",
        "data": [
          { "label": "2026-01", "value": 22.4 },
          { "label": "2026-02", "value": 21.4 }
        ]
      }
    }
  ]
}
```

## UI architecture and file ownership

```text
src/
  api/
    client.ts          # shared fetch wrapper + error handling
    contracts.ts       # adapter selection + response-to-artifact mapping
    wsClient.ts        # websocket lifecycle + reconnect/backoff for streaming chat
    mockAdapter.ts     # local deterministic-ish fake responses
    realAdapter.ts     # POST /api/chat integration
  hooks/
    usePromptSubmission.ts # chat submit orchestration (busy state + streaming call)
  app/
    AppShell.tsx       # 3-panel grid composition
    providers.tsx      # BrowserRouter + QueryClientProvider
  components/
    layout/
      LeftSidebar.tsx      # artifact history navigation
      CenterWorkspace.tsx  # active artifact switchboard
      RightPanel.tsx       # chat input/submission + transcript rendering
    artifacts/
      DataExplorationView.tsx
      BacktestView.tsx
      DiagnosticsView.tsx
      ComparisonView.tsx
      AnalysisNotebookView.tsx
      StreamingProgressView.tsx
  store/
    uiStore.ts         # chat/artifacts/session + streaming progress state (Zustand)
  types/
    api.ts             # transport-level request/response types
    artifact.ts        # artifact payload models
```

## Important implementation notes

- There are two session ids today:
  - `uiStore.sessionId` (store-level)
  - `sessionId` in `src/api/contracts.ts` (request-level)
    They are currently separate. Streaming uses `uiStore.sessionId`, while non-streaming helpers use the module-level `sessionId`.
    Unify them if strict session consistency is needed.
- Streaming visibility in center workspace is intent-gated:
  - `CenterWorkspace` renders `StreamingProgressView` only when `streamingIntent` is
    one of `data_exploration | strategy_plan | backtest`.
  - if backend emits a new intent outside that set, center panel falls back to artifact view.
- Streaming UI ownership:
  - `StreamingProgressView` (center panel) owns streaming timeline, current tool state,
    and streamed text rendering.
  - `RightPanel` shows only persisted chat messages plus a lightweight `Thinking...`
    indicator while a request is in progress.
- Right panel supports lightweight markdown formatting in assistant messages:
  - bullet lines starting with `- `
  - bold spans like `**text**`
- Data exploration view can expand/collapse verbose timeline content and pretty-print
  JSON-like text where possible.
- Analysis notebook should distinguish:
  - planning/thinking blocks
  - analysis evidence blocks (metric/table/chart/error/backtest/text)
- Keep notebook timeline readable while preserving full reasoning trace.

## Backend validation checklist

1. Set `VITE_USE_MOCK_API=false`.
2. Set `VITE_API_BASE_URL` to running backend.
3. Start frontend (`npm run dev`) and send prompts in the right panel.
4. Confirm:
   - streaming progress appears in center panel for artifact intents
   - tool progress row updates from running -> done
   - timeline entries append live during generation
   - streamed response text appears in center progress view under current action row
   - right panel shows `Thinking...` while busy (no timeline/tool/live text rendering there)
   - assistant text renders in transcript
   - artifacts appear in left sidebar
   - selecting artifacts updates center view
   - data exploration artifacts show agent steps when `validationTimeline` is present
   - analysis notebook artifacts render block sections (metric/table/chart/text/error/backtest)

Notebook mock validation prompt examples (for mock/contract testing):

- "what is the covariance between AAPL and NVDA after this backtest?"
- "diagnostics follow up, investigate further with a notebook"
- "build notebook blocks for this result"

## How to add a new artifact type

1. Add type + payload shape in `src/types/artifact.ts`.
2. Add API type handling in `src/types/api.ts` if needed.
3. Add title mapping and artifact creation logic in `src/api/contracts.ts`.
4. Create renderer component in `src/components/artifacts/`.
5. Wire renderer branch in `src/components/layout/CenterWorkspace.tsx`.
6. Add/update mock payload in `src/api/mockAdapter.ts` for local testing.

For `analysis_notebook`, define a block contract first (`kind` + `content` shape),
then make renderer branches in `AnalysisNotebookView.tsx` deterministic by block kind.

Important:

- The model should choose chart type through block data (`content.chartType`), not through UI heuristics.
- Current renderer includes explicit branches for all supported chart types above.

## Theme accents

Use these oranges consistently for chart/artifact highlights:

- `#ff6800` primary
- `#ef5d28` secondary
