export interface Message {
  role: string
  content: string
}

export type WorkflowKind = 'analyst' | 'validation'

export interface ScalarParameter {
  value: string | boolean | number
  description: string
  unit?: string | null
}

export interface FrozenHypothesis {
  hypothesis_id: string
  hypothesis_version: number
  thesis: string
  rationale: string
  universe: string[]
  signal_description: string
  entry_rule: string
  exit_rule: string
  holding_period?: string | null
  parameters: Record<string, ScalarParameter>
  benchmark: string
  supporting_evidence: string[]
}

export interface ValidationJobRequest {
  hypothesis: FrozenHypothesis
}

export interface JobSpec {
  session_id: string
  message: string
  workflow_kind: WorkflowKind
  validation_request: ValidationJobRequest | null
  history: Message[]
  skills: string[]
  params: Record<string, unknown>
}

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed'

export interface AnalystTextResult {
  text: string
}

export interface SymbolCoverage {
  symbol: string
  requested_start_date: string
  requested_end_date: string
  actual_start_date: string | null
  actual_end_date: string | null
  observation_count: number
  has_test_window_data: boolean
}

export interface MarketDataSnapshotMetadata {
  request: {
    provider: string
    test_start_date: string
    test_end_date: string
    date_selection_rationale: string
    warmup_trading_days: number
    interval: string
    auto_adjust: boolean
    actions: boolean
    repair: boolean
    prepost: boolean
  }
  provider: string
  provider_library_version: string
  fetched_at: string
  data_hash: string
  coverage: SymbolCoverage[]
  warnings: string[]
}

export interface InvestigatorConclusion {
  conclusion_id: string
  text: string
  evidence_refs: string[]
}

export interface InvestigatorReport {
  investigator: string
  conclusions: InvestigatorConclusion[]
}

export interface ValidationVerdict {
  outcome: string
  reasoning: string
  conclusion_refs: string[]
  evidence_refs: string[]
  limitations: string[]
}

export interface CompiledEvidenceView {
  experiment_id: string
  evidence_ref: string
  conclusion_ids: string[]
  view_type: string
  data: unknown
}

export interface ValidationExperimentResult {
  experiment_id: string
  hypothesis_id: string
  status: 'completed' | 'insufficient_evidence'
  spec_hash: string
  data_snapshot: MarketDataSnapshotMetadata | null
  evidence: {
    experiment?: {
      data_hash?: string
    }
  } | null
  failure: {
    stage: string
    error_type: string
    message: string
  } | null
}

export interface ValidationRunResult {
  experiment: ValidationExperimentResult
  investigator_reports: InvestigatorReport[]
  verdict: ValidationVerdict
  report: {
    experiment_id: string
    views: CompiledEvidenceView[]
  }
}

export type JobResultEnvelope =
  | {
      schema_version: string
      kind: 'analyst_text'
      payload: AnalystTextResult
    }
  | {
      schema_version: string
      kind: 'validation_run'
      payload: ValidationRunResult
    }

export interface RuntimeJob {
  job_id: string
  spec: JobSpec
  status: JobStatus
  result: JobResultEnvelope | null
  error: string | null
  created_at: number
  updated_at: number
}

export type TraceKind =
  | 'subagent_start'
  | 'subagent_end'
  | 'tool_call'
  | 'tool_result'
  | 'thought'
  | 'text'
  | 'workflow_stage'
  | 'done'

export interface TraceEvent {
  kind: TraceKind
  actor: string
  name: string | null
  text: string | null
  ts: number
}
