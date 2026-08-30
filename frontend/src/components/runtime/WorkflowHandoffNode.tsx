import type { WorkflowAgent } from '@/api/runtimeWorkflowTypes'
import {
  workflowNodeAccent,
  workflowNodeStatusLabel,
  workflowNodeStatusTextTone,
  workflowNodeTone,
} from './workflowNodeTone'

interface WorkflowHandoffNodeProps {
  agent: WorkflowAgent
  selected: boolean
  onSelect: (agentId: string) => void
}

function handoffSummary(agent: WorkflowAgent): string {
  if (agent.summary) return agent.summary.replace(/\s+/g, ' ').trim()
  if (agent.status === 'running') return 'Collecting Analyst claims and evidence.'
  if (agent.status === 'pending') return 'Waiting for the Analyst Team.'
  if (agent.status === 'skipped') return 'No evidence bundle was produced.'
  if (agent.status === 'failed') return 'The Analyst handoff did not complete.'
  return 'Analyst evidence is ready for Research.'
}

function DatabaseIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" className="size-6" aria-hidden="true">
      <ellipse cx="12" cy="5.5" rx="7.5" ry="3" stroke="currentColor" strokeWidth="1.6" />
      <path d="M4.5 5.5v6c0 1.65 3.36 3 7.5 3s7.5-1.35 7.5-3v-6" stroke="currentColor" strokeWidth="1.6" />
      <path d="M4.5 11.5v6c0 1.65 3.36 3 7.5 3s7.5-1.35 7.5-3v-6" stroke="currentColor" strokeWidth="1.6" />
    </svg>
  )
}

export function WorkflowHandoffNode({ agent, selected, onSelect }: WorkflowHandoffNodeProps) {
  return (
    <button
      type="button"
      onClick={() => onSelect(agent.id)}
      aria-pressed={selected}
      className={`workflow-node-enter mx-auto flex w-full max-w-sm items-center gap-3 rounded-2xl border px-4 py-3 text-left transition-colors duration-300 ease-out ${workflowNodeTone(agent.status)} ${selected ? 'ring-2 ring-primary-border' : 'hover:border-border-emphasis'}`}
    >
      <span className={`inline-flex size-11 shrink-0 items-center justify-center rounded-xl border ${workflowNodeAccent(agent.status)}`}>
        <DatabaseIcon />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-[10px] font-semibold uppercase tracking-[0.14em] text-primary">Analyst handoff</span>
        <span className="mt-0.5 block text-sm font-semibold text-content">{agent.displayName}</span>
        <span className="mt-0.5 block truncate text-xs text-content-muted" title={handoffSummary(agent)}>
          {handoffSummary(agent)}
        </span>
      </span>
      <span className={`self-start text-[10px] font-semibold uppercase tracking-[0.1em] ${workflowNodeStatusTextTone(agent.status)}`}>
        {workflowNodeStatusLabel(agent.status)}
      </span>
    </button>
  )
}
