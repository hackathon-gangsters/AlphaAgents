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

function cleanCopy(value: string | null | undefined): string | null {
  const copy = value?.replace(/\s+/g, ' ').trim()
  return copy || null
}

function analystOutcome(agent: WorkflowAgent): string | null {
  const report = agent.analystReport
  if (!report) return null

  if (report.findings.length > 0) {
    const count = report.findings.length
    const claim = cleanCopy(report.findings[0]?.claim)
    return claim
      ? `${count} ${count === 1 ? 'finding' : 'findings'} · ${claim}`
      : `${count} ${count === 1 ? 'finding' : 'findings'}`
  }

  const limitation = cleanCopy(report.limitations[0])
  return limitation ? `No findings · ${limitation}` : 'No evidence-backed findings'
}

function outcome(agent: WorkflowAgent): string {
  if (agent.status === 'running') {
    const progress = cleanCopy(agent.description)
    return progress ? `In progress · ${progress}` : 'Working…'
  }
  if (agent.status === 'pending') return 'Waiting to start'
  if (agent.status === 'skipped') return 'Not needed for this run'
  if (agent.status === 'failed') return 'Couldn’t complete'

  return analystOutcome(agent)
    ?? cleanCopy(agent.summary)
    ?? 'No reportable outcome'
}

export function WorkflowNode({ agent, selected, onSelect }: WorkflowNodeProps) {
  const nodeOutcome = outcome(agent)
  const status = workflowNodeStatusLabel(agent.status)
  const showExpandedOutcome = agent.status === 'completed' && (
    agent.team === 'analyst' || agent.stage.endsWith('_investigator')
  )

  return (
    <button
      type="button"
      onClick={() => onSelect(agent.id)}
      aria-pressed={selected}
      aria-label={`${agent.displayName}. ${status}. ${nodeOutcome}.`}
      className={`h-full min-h-[4.5rem] w-full rounded-xl border px-3 py-2.5 text-left transition-colors duration-300 ease-out ${workflowNodeTone(agent.status)} ${selected ? 'ring-2 ring-primary-border' : 'hover:border-border-emphasis'}`}
    >
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="min-w-0 flex-1 truncate text-sm font-semibold text-content">{agent.displayName}</h3>
        <span className={`shrink-0 text-[10px] font-semibold uppercase tracking-[0.1em] ${workflowNodeStatusTextTone(agent.status)}`}>
          {status}
        </span>
      </div>
      <p
        className={`mt-1 text-xs leading-5 text-content-muted ${showExpandedOutcome ? 'line-clamp-2 min-h-10' : 'truncate'}`}
        title={nodeOutcome}
      >
        {nodeOutcome}
      </p>
    </button>
  )
}
