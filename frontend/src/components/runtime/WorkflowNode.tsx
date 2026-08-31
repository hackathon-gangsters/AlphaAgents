import type { WorkflowAgent } from '@/api/runtimeWorkflowTypes'
import {
  workflowNodeStatusLabel,
  workflowNodeStatusTextTone,
  workflowNodeTone,
} from './workflowNodeTone'

interface WorkflowNodeProps {
  agent: WorkflowAgent
  selected: boolean
  onSelect: (agentId: string) => void
}

function formatDuration(seconds?: number): string {
  if (seconds === undefined) return '—'
  if (seconds < 10) return `${seconds.toFixed(1)}s`
  return `${Math.round(seconds)}s`
}

function summary(agent: WorkflowAgent): string {
  if (agent.summary) return agent.summary.replace(/\s+/g, ' ').trim()
  if (agent.status === 'running') return 'Working on this stage…'
  if (agent.status === 'pending') return 'Waiting to start.'
  if (agent.status === 'skipped') return 'Not reached in this campaign.'
  if (agent.status === 'completed' && agent.team === 'analyst') {
    return 'Completed; no structured output was found in the loaded trace.'
  }
  if (agent.status === 'completed') return 'Completed successfully.'
  return 'No stage summary is available.'
}

const KIND_LABEL: Record<WorkflowAgent['kind'], string> = {
  orchestrator: 'Coordinator',
  agent: 'Agent',
  deterministic: 'Deterministic',
  artifact: 'Artifact',
}

export function WorkflowNode({ agent, selected, onSelect }: WorkflowNodeProps) {
  return (
    <button
      type="button"
      onClick={() => onSelect(agent.id)}
      aria-pressed={selected}
      className={`h-full w-full rounded-xl border p-3.5 text-left transition-colors duration-300 ease-out ${workflowNodeTone(agent.status)} ${selected ? 'ring-2 ring-primary-border' : 'hover:border-border-emphasis'}`}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-content-muted">
          {KIND_LABEL[agent.kind]}
        </p>
        <span className={`text-[10px] font-semibold uppercase tracking-[0.1em] ${workflowNodeStatusTextTone(agent.status)}`}>
          {workflowNodeStatusLabel(agent.status)}
        </span>
      </div>
      <h3 className="mt-2 text-sm font-semibold text-content">{agent.displayName}</h3>
      <p className="mt-1 line-clamp-2 min-h-10 text-xs leading-5 text-content-muted">{summary(agent)}</p>
      <div className="mt-3 flex items-center gap-3 border-t border-border pt-2.5 text-[11px] text-content-muted">
        <span>{agent.tools.length} {agent.tools.length === 1 ? 'tool' : 'tools'}</span>
        <span aria-hidden="true">·</span>
        <span>{formatDuration(agent.durationSeconds)}</span>
      </div>
    </button>
  )
}
