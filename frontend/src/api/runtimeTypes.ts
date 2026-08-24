export interface Message {
  role: string
  content: string
}

export interface JobSpec {
  session_id: string
  message: string
  history: Message[]
  skills: string[]
  params: Record<string, unknown>
}

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed'

export interface RuntimeJob {
  job_id: string
  spec: JobSpec
  status: JobStatus
  result: string | null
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
  | 'done'

export interface TraceEvent {
  kind: TraceKind
  actor: string
  name: string | null
  text: string | null
  ts: number
}
