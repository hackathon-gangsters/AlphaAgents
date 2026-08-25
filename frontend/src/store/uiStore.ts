import { create } from 'zustand'
import type { ClarificationQuestion, ValidationTimelineEntry } from '@/types/api'
import type { ProcessPayload, ResearchArtifact } from '@/types/artifact'
import type { StrategyConfig } from '@/types/strategy'

type ChatRole = 'user' | 'assistant'

interface StrategyReadyActionCard {
  type: 'strategy_ready'
  strategyConfig: StrategyConfig
  assumptions: string[]
}

interface BacktestActionsCard {
  type: 'backtest_actions'
  runId: string
  strategyConfig: StrategyConfig
}

export type ChatActionCard = StrategyReadyActionCard | BacktestActionsCard

export interface ChatMessage {
  id: string
  role: ChatRole
  text: string
  createdAt: string
  actionCard?: ChatActionCard
}

interface ClarificationState {
  requestId: string
  prompt: string
  questions: ClarificationQuestion[]
}

export interface AnalysisToolCall {
  tool: string
  args: Record<string, unknown>
  result?: string
  status: 'running' | 'done'
}

export interface AnalysisStage {
  name: string
  label: string
  index: number
  total: number
  status: 'running' | 'complete' | 'failed' | 'rewind'
  thinking: string
  toolCalls: AnalysisToolCall[]
  output?: string
}

interface UiState {
  sessionId: string
  hasStartedSession: boolean
  isPromptPending: boolean
  artifacts: ResearchArtifact[]
  activeArtifactId?: string
  activeProcessArtifactId?: string
  pendingRunId?: string
  runProgress?: string
  draftStrategy?: StrategyConfig
  strategyAssumptions: string[]
  clarification?: ClarificationState
  chat: ChatMessage[]
  streamingText: string
  streamingTimeline: ValidationTimelineEntry[]
  streamingToolStatus: { tool: string; status: 'running' | 'done' } | null
  streamingIntent: string | null
  analysisStages: AnalysisStage[]
  completedBacktestStrategyArtifactIds: string[]
  runningBacktestStrategyArtifactIds: string[]
  addArtifact: (artifact: ResearchArtifact, makeActive?: boolean) => void
  startProcessArtifact: (intent: string) => void
  updateActiveProcessArtifact: (updates: Partial<ProcessPayload>) => void
  completeActiveProcessArtifact: (status: 'completed' | 'failed', error?: string) => void
  setActiveArtifact: (artifactId: string) => void
  setPendingRun: (runId?: string, progress?: string) => void
  setDraftStrategy: (strategy?: StrategyConfig, assumptions?: string[]) => void
  setClarification: (clarification?: ClarificationState) => void
  addChatMessage: (role: ChatRole, text: string, actionCard?: ChatActionCard) => void
  setHasStartedSession: (hasStartedSession: boolean) => void
  setIsPromptPending: (isPromptPending: boolean) => void
  appendStreamingText: (delta: string) => void
  addStreamingTimelineEntry: (entry: ValidationTimelineEntry) => void
  setStreamingToolStatus: (status: { tool: string; status: 'running' | 'done' } | null) => void
  setStreamingIntent: (intent: string | null) => void
  finalizeStreaming: () => void
  addAnalysisStage: (stage: Omit<AnalysisStage, 'status' | 'thinking' | 'toolCalls' | 'output'>) => void
  endAnalysisStage: (name: string, status: AnalysisStage['status'], output?: string) => void
  appendAnalysisThinking: (text: string) => void
  addAnalysisToolCall: (tool: string, args: Record<string, unknown>) => void
  endAnalysisToolCall: (tool: string, result: string) => void
  markStrategyBacktestCompleted: (artifactId: string) => void
  setStrategyBacktestRunning: (artifactId: string, isRunning: boolean) => void
}

const createId = (prefix: string): string => `${prefix}_${Math.random().toString(36).slice(2, 10)}`
const formatIntentLabel = (intent: string): string =>
  intent
    .split('_')
    .map((word) => (word ? `${word[0].toUpperCase()}${word.slice(1)}` : word))
    .join(' ')

function findLastRunningStageIndex(stages: AnalysisStage[]): number {
  for (let index = stages.length - 1; index >= 0; index -= 1) {
    if (stages[index].status === 'running') {
      return index
    }
  }
  return -1
}

function findLastRunningToolCallIndex(calls: AnalysisToolCall[], tool: string): number {
  for (let index = calls.length - 1; index >= 0; index -= 1) {
    const call = calls[index]
    if (call.tool === tool && call.status === 'running') {
      return index
    }
  }
  return -1
}

export const useUiStore = create<UiState>((set) => ({
  sessionId: createId('session'),
  hasStartedSession: false,
  isPromptPending: false,
  artifacts: [],
  strategyAssumptions: [],
  chat: [],
  streamingText: '',
  streamingTimeline: [],
  streamingToolStatus: null,
  streamingIntent: null,
  analysisStages: [],
  completedBacktestStrategyArtifactIds: [],
  runningBacktestStrategyArtifactIds: [],
  addArtifact: (artifact, makeActive = true) =>
    set((state) => ({
      artifacts: [artifact, ...state.artifacts],
      activeArtifactId: makeActive ? artifact.id : state.activeArtifactId,
    })),
  startProcessArtifact: (intent) =>
    set((state) => {
      const startedAt = new Date().toISOString()
      const processArtifact: ResearchArtifact = {
        id: createId('artifact'),
        type: 'process',
        title: `Process - ${formatIntentLabel(intent)}`,
        createdAt: startedAt,
        inputsSummary: '',
        resultSummary: 'In progress',
        payload: {
          intent,
          status: 'running',
          startedAt,
        },
      }

      return {
        artifacts: [processArtifact, ...state.artifacts],
        activeArtifactId: processArtifact.id,
        activeProcessArtifactId: processArtifact.id,
      }
    }),
  updateActiveProcessArtifact: (updates) =>
    set((state) => {
      if (!state.activeProcessArtifactId) return {}

      const artifacts = state.artifacts.map((artifact) => {
        if (artifact.id !== state.activeProcessArtifactId || artifact.type !== 'process') return artifact

        const payload = artifact.payload as ProcessPayload
        const nextIntent = updates.intent ?? payload.intent
        const nextPayload: ProcessPayload = {
          ...payload,
          ...updates,
          intent: nextIntent,
        }

        return {
          ...artifact,
          title: `Process - ${formatIntentLabel(nextIntent)}`,
          payload: nextPayload,
        }
      })

      return { artifacts }
    }),
  completeActiveProcessArtifact: (status, error) =>
    set((state) => {
      if (!state.activeProcessArtifactId) return {}

      const completedAt = new Date().toISOString()
      const artifacts = state.artifacts.map((artifact) => {
        if (artifact.id !== state.activeProcessArtifactId || artifact.type !== 'process') return artifact

        const payload = artifact.payload as ProcessPayload
        return {
          ...artifact,
          resultSummary: status === 'completed' ? 'Completed' : 'Failed',
          payload: {
            ...payload,
            status,
            completedAt,
            error: status === 'failed' ? error : undefined,
            streamingText: state.streamingText,
            streamingTimeline: state.streamingTimeline,
            streamingToolStatus: state.streamingToolStatus,
            analysisStages: state.analysisStages,
          },
        }
      })

      return {
        artifacts,
        activeProcessArtifactId: undefined,
      }
    }),
  setActiveArtifact: (artifactId) => set(() => ({ activeArtifactId: artifactId })),
  setPendingRun: (runId, progress) => set(() => ({ pendingRunId: runId, runProgress: progress })),
  setDraftStrategy: (strategy, assumptions = []) =>
    set(() => ({ draftStrategy: strategy, strategyAssumptions: assumptions })),
  setClarification: (clarification) => set(() => ({ clarification })),
  addChatMessage: (role, text, actionCard) =>
    set((state) => ({
      chat: [
        ...state.chat,
        {
          id: createId('msg'),
          role,
          text,
          createdAt: new Date().toISOString(),
          actionCard,
        },
      ],
    })),
  setHasStartedSession: (hasStartedSession) => set(() => ({ hasStartedSession })),
  setIsPromptPending: (isPromptPending) => set(() => ({ isPromptPending })),
  appendStreamingText: (delta) =>
    set((state) => ({ streamingText: state.streamingText + delta })),
  addStreamingTimelineEntry: (entry) =>
    set((state) => ({ streamingTimeline: [...state.streamingTimeline, entry] })),
  setStreamingToolStatus: (status) => set(() => ({ streamingToolStatus: status })),
  setStreamingIntent: (intent) => set(() => ({ streamingIntent: intent })),
  finalizeStreaming: () =>
    set(() => ({
      streamingText: '',
      streamingTimeline: [],
      streamingToolStatus: null,
      streamingIntent: null,
      analysisStages: [],
    })),
  addAnalysisStage: (stage) =>
    set((state) => ({
      analysisStages: [
        ...state.analysisStages,
        { ...stage, status: 'running', thinking: '', toolCalls: [] },
      ],
    })),
  endAnalysisStage: (name, status, output) =>
    set((state) => ({
      analysisStages: state.analysisStages.map((s) =>
        s.name === name ? { ...s, status, output: output ?? s.output } : s,
      ),
    })),
  appendAnalysisThinking: (text) =>
    set((state) => {
      const stages = [...state.analysisStages]
      const idx = findLastRunningStageIndex(stages)
      if (idx >= 0) {
        const current = stages[idx]
        stages[idx] = { ...current, thinking: current.thinking + text }
      }
      return { analysisStages: stages }
    }),
  addAnalysisToolCall: (tool, args) =>
    set((state) => {
      const stages = [...state.analysisStages]
      const idx = findLastRunningStageIndex(stages)
      if (idx >= 0) {
        const current = stages[idx]
        stages[idx] = {
          ...current,
          toolCalls: [...current.toolCalls, { tool, args, status: 'running' }],
        }
      }
      return { analysisStages: stages }
    }),
  endAnalysisToolCall: (tool, result) =>
    set((state) => {
      const stages = [...state.analysisStages]
      const idx = findLastRunningStageIndex(stages)
      if (idx >= 0) {
        const current = stages[idx]
        const calls = [...current.toolCalls]
        const callIdx = findLastRunningToolCallIndex(calls, tool)
        if (callIdx >= 0) {
          calls[callIdx] = { ...calls[callIdx], status: 'done', result }
        }
        stages[idx] = { ...current, toolCalls: calls }
      }
      return { analysisStages: stages }
    }),
  markStrategyBacktestCompleted: (artifactId) =>
    set((state) => ({
      completedBacktestStrategyArtifactIds: state.completedBacktestStrategyArtifactIds.includes(artifactId)
        ? state.completedBacktestStrategyArtifactIds
        : [...state.completedBacktestStrategyArtifactIds, artifactId],
    })),
  setStrategyBacktestRunning: (artifactId, isRunning) =>
    set((state) => {
      if (isRunning) {
        return {
          runningBacktestStrategyArtifactIds: state.runningBacktestStrategyArtifactIds.includes(artifactId)
            ? state.runningBacktestStrategyArtifactIds
            : [...state.runningBacktestStrategyArtifactIds, artifactId],
        }
      }

      return {
        runningBacktestStrategyArtifactIds: state.runningBacktestStrategyArtifactIds.filter((id) => id !== artifactId),
      }
    }),
}))

export const selectActiveArtifact = (state: UiState): ResearchArtifact | undefined =>
  state.artifacts.find((artifact) => artifact.id === state.activeArtifactId)
