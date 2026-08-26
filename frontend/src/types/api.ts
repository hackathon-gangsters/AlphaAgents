import type { ResearchArtifact } from '@/types/artifact'

// ---------------------------------------------------------------------------
// Chat API (single endpoint)
// ---------------------------------------------------------------------------

export type ArtifactType =
  | 'data_exploration'
  | 'strategy_plan'
  | 'backtest'
  | 'diagnostics'
  | 'comparison'
  | 'analysis_notebook'
  | 'advisor'
  | 'general'
  | 'post_backtest_analysis'

export interface ArtifactData {
  type: ArtifactType
  payload: Record<string, unknown>
}

export interface ClarificationQuestion {
  id: string
  question: string
  kind?: 'text' | 'select' | 'multi_select'
  options?: Array<{ label: string; value: string }>
}

export interface ChatRequest {
  session_id: string
  message: string
}

export interface ChatResponse {
  session_id: string
  message: string
  data: ArtifactData | null
}

export interface ChatAdapter {
  chat(request: ChatRequest): Promise<ChatResponse>
}

export type PromptResult =
  | { type: 'chat_response'; message: string; artifacts?: ResearchArtifact[] }

// ---------------------------------------------------------------------------
// WebSocket streaming events
// ---------------------------------------------------------------------------

export const StreamEventType = {
  INTENT: 'intent',
  TIMELINE: 'timeline',
  TOOL_START: 'tool_start',
  TOOL_END: 'tool_end',
  TEXT_DELTA: 'text_delta',
  ARTIFACT: 'artifact',
  DONE: 'done',
  ERROR: 'error',
  STAGE_START: 'stage_start',
  STAGE_END: 'stage_end',
  THINKING: 'thinking',
} as const

export type StreamEventType = (typeof StreamEventType)[keyof typeof StreamEventType]

export interface StreamEvent {
  type: StreamEventType
  payload: string
}

export interface ValidationTimelineEntry {
  label: string
  content?: string
}
