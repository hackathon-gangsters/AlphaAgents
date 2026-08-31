import type {
  AnalystOutput,
  DiscoveryResult,
  JobResultEnvelope,
  ProgressiveFinalistValidation,
  ProgressiveInvestigatorReport,
  ProgressiveValidationExperiment,
  ResearchTeamInput,
  RuntimeStageArtifactKind,
  StrategyPreflightReport,
  StrategyResearchResult,
  StrategySelection,
  ThesisResearchResult,
  TraceKind,
  ValidationVerdict,
  WorkflowKind,
} from '@/api/runtimeTypes'

export type WorkflowStatus = 'pending' | 'running' | 'completed' | 'failed' | 'skipped'

export type WorkflowEvidenceStatus = 'loading' | 'ready' | 'error'

export type WorkflowNodeKind = 'orchestrator' | 'agent' | 'deterministic' | 'artifact'

export type WorkflowTeam =
  | 'workflow'
  | 'analyst'
  | 'handoff'
  | 'research'
  | 'validation'
  | 'campaign'

export interface WorkflowActivity {
  id: string
  kind: Exclude<TraceKind, 'thought' | 'done' | 'artifact' | 'diagnostic'>
  name: string | null
  text: string | null
  ts: number
  elapsedSeconds: number
}

export type WorkflowStageArtifactPayload =
  | ThesisResearchResult
  | StrategyResearchResult
  | StrategyPreflightReport
  | DiscoveryResult
  | StrategySelection
  | ProgressiveValidationExperiment
  | ProgressiveInvestigatorReport
  | ValidationVerdict
  | ProgressiveFinalistValidation

export interface WorkflowStageArtifact {
  kind: RuntimeStageArtifactKind
  stage: string
  executionId?: string
  payload: WorkflowStageArtifactPayload
  ts: number
}

export interface WorkflowOutputAttempt {
  attempt: number
  text: string
  updatedAt: number
}

export interface WorkflowToolCall {
  id: string
  name: string
  input: string | null
  result: string | null
  status: 'running' | 'completed' | 'unresolved'
  startedAt: number
  completedAt?: number
}

export interface WorkflowEvidenceRecord {
  evidenceId: string
  observationEndDate?: string
  data: Record<string, unknown>
}

export interface WorkflowAgent {
  id: string
  name: string
  displayName: string
  kind: WorkflowNodeKind
  stage: string
  team: WorkflowTeam
  groupId: string
  groupLabel: string
  description: string
  order: number
  executionId?: string
  parentId?: string
  status: WorkflowStatus
  summary: string | null
  analystReport?: AnalystOutput
  handoffPayload?: ResearchTeamInput
  artifact?: WorkflowStageArtifact
  outputAttempts: WorkflowOutputAttempt[]
  startedAt: number
  completedAt?: number
  durationSeconds?: number
  activities: WorkflowActivity[]
  tools: WorkflowToolCall[]
}

export interface RuntimeWorkflowViewModel {
  id: string
  question: string
  workflowKind: WorkflowKind
  status: WorkflowStatus
  createdAt: number
  updatedAt: number
  result: string | null
  resultEnvelope: JobResultEnvelope | null
  evidence: WorkflowEvidenceRecord[]
  evidenceStatus: WorkflowEvidenceStatus
  evidenceError: string | null
  error: string | null
  rootAgentId: string
  agents: WorkflowAgent[]
}
