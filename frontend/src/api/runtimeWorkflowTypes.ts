import type { TraceKind } from '@/api/runtimeTypes'

export type WorkflowStatus = 'pending' | 'running' | 'completed' | 'failed'

export interface WorkflowActivity {
  id: string
  kind: Exclude<TraceKind, 'thought' | 'done'>
  name: string | null
  text: string | null
  ts: number
  elapsedSeconds: number
}

export interface WorkflowToolCall {
  id: string
  name: string
  input: string | null
  result: string | null
  status: 'running' | 'completed'
  startedAt: number
  completedAt?: number
}

export interface WorkflowAgent {
  id: string
  name: string
  displayName: string
  kind: 'orchestrator' | 'agent'
  parentId?: string
  status: WorkflowStatus
  summary: string | null
  startedAt: number
  completedAt?: number
  durationSeconds?: number
  activities: WorkflowActivity[]
  tools: WorkflowToolCall[]
}

export interface RuntimeWorkflowViewModel {
  id: string
  question: string
  status: WorkflowStatus
  createdAt: number
  updatedAt: number
  result: string | null
  error: string | null
  rootAgentId: string
  agents: WorkflowAgent[]
}
