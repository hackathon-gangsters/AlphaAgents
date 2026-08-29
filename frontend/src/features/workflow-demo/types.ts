export type WorkflowNodeKind = 'agent' | 'deterministic' | 'artifact'

export type NodeStatus = 'pending' | 'running' | 'completed' | 'failed'

export type WorkflowEventKind =
  | 'stage_start'
  | 'stage_complete'
  | 'stage_failed'
  | 'thought'
  | 'text'
  | 'tool_call'
  | 'tool_result'
  | 'warning'

export interface MetricArtifact {
  kind: 'metrics'
  title: string
  items: Array<{ label: string; value: string }>
}

export interface TextArtifact {
  kind: 'text'
  title: string
  body: string
}

export interface TableArtifact {
  kind: 'table'
  title: string
  columns: string[]
  rows: string[][]
}

export interface CodeArtifact {
  kind: 'code'
  title: string
  language: string
  code: string
}

export interface LineChartArtifact {
  kind: 'line_chart'
  title: string
  labels: string[]
  values: number[]
  unit: string
}

export type DemoArtifact =
  | MetricArtifact
  | TextArtifact
  | TableArtifact
  | CodeArtifact
  | LineChartArtifact

export interface WorkflowNode {
  id: string
  label: string
  team: 'Input' | 'Analyst Team' | 'Research Team' | 'Validation Team' | 'Campaign'
  description: string
  kind: WorkflowNodeKind
  resultSummary?: string
  artifact?: DemoArtifact
}

export interface WorkflowEvent {
  atMs: number
  actorId: string
  kind: WorkflowEventKind
  text: string
  name?: string
  toolCallId?: string
}

export interface ToolRunState {
  id: string
  name: string
  input: string
  result?: string
  status: 'running' | 'completed' | 'failed'
}

export interface NodeRunState {
  status: NodeStatus
  startedAtMs?: number
  completedAtMs?: number
  events: WorkflowEvent[]
  tools: ToolRunState[]
  warnings: string[]
}

export type DemoRunPhase = 'landing' | 'running' | 'completed'
