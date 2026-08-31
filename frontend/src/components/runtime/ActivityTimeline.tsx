import { useId, useState } from 'react'

import type {
  WorkflowActivity,
  WorkflowAgent,
  WorkflowOutputAttempt,
  WorkflowToolCall,
} from '@/api/runtimeWorkflowTypes'
import { friendlyToolLabel } from './evidencePresentation'
import { DisclosureChevron } from './DisclosureChevron'

type ActivityItem =
  | { id: string; kind: 'tool'; timestamp: number; tool: WorkflowToolCall }
  | { id: string; kind: 'output'; timestamp: number; output: WorkflowOutputAttempt }
  | { id: string; kind: 'event'; timestamp: number; activity: WorkflowActivity }

type ActivityStatus = 'running' | 'completed' | 'failed' | 'unresolved' | 'skipped' | 'unknown'

function humanize(value: string | null | undefined, fallback: string): string {
  if (!value) return fallback
  return value
    .replace(/^ask_/, '')
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^./, (character) => character.toUpperCase())
}

function eventLabel(activity: WorkflowActivity): string {
  const name = humanize(activity.name, 'stage')
  if (activity.kind === 'text') return 'Generated output'
  if (activity.kind === 'subagent_start') return `Started ${name}`
  if (activity.kind === 'subagent_end') return `Completed ${name}`
  if (activity.kind === 'workflow_stage') {
    const status = activity.text?.split(';', 1)[0]?.trim().toLowerCase()
    if (status === 'started') return `Started ${name}`
    if (status === 'completed') return `Completed ${name}`
    if (status === 'failed') return `Failed ${name}`
    if (status === 'skipped') return `Skipped ${name}`
    if (status === 'repair_started') return `Repairing ${name}`
    return `${name} updated`
  }
  return humanize(activity.name, 'Recorded activity')
}

function ActivityIcon({ kind }: { kind: ActivityItem['kind'] | WorkflowActivity['kind'] }) {
  const paths = kind === 'tool'
    ? <path d="M7.5 6.5 4 10l3.5 3.5M12.5 6.5 16 10l-3.5 3.5M10.8 4.5 9.2 15.5" />
    : kind === 'output'
      ? <><path d="M5 3.5h7l3 3v10H5z" /><path d="M12 3.5v3h3M7.5 10h5M7.5 13h4" /></>
      : kind === 'subagent_start' || kind === 'subagent_end'
        ? <><circle cx="10" cy="7" r="2.5" /><path d="M4.5 16c.9-2.4 2.8-3.6 5.5-3.6s4.6 1.2 5.5 3.6" /></>
        : <><circle cx="10" cy="10" r="5.5" /><path d="M10 7v3.2l2.2 1.3" /></>

  return (
    <span className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center text-content-muted" aria-hidden="true">
      <svg viewBox="0 0 20 20" fill="none" className="size-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
        {paths}
      </svg>
    </span>
  )
}

function StatusDot({ status }: { status: ActivityStatus }) {
  const tone: Record<ActivityStatus, string> = {
    running: 'bg-primary animate-pulse',
    completed: 'bg-success',
    failed: 'bg-danger',
    unresolved: 'bg-warning',
    skipped: 'bg-content-subtle',
    unknown: 'bg-content-subtle',
  }
  const label: Record<ActivityStatus, string> = {
    running: 'Running',
    completed: 'Completed',
    failed: 'Failed',
    unresolved: 'Result unavailable',
    skipped: 'Skipped',
    unknown: 'Status unknown',
  }

  return (
    <span className={`size-2 shrink-0 rounded-full ${tone[status]}`}>
      <span className="sr-only">{label[status]}</span>
    </span>
  )
}

function Payload({ label, value }: { label: string; value: string | null }) {
  if (!value) return null
  return (
    <div>
      <p className="mb-1 text-[10px] font-semibold uppercase tracking-[0.13em] text-content-muted">{label}</p>
      <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words font-mono text-xs leading-5 text-content-secondary">
        {value}
      </pre>
    </div>
  )
}

function ToolActivity({ tool }: { tool: WorkflowToolCall }) {
  const friendlyLabel = friendlyToolLabel(tool.name)
  const label = tool.status === 'running'
    ? friendlyLabel ? `Working: ${friendlyLabel.toLowerCase()}` : `Running ${humanize(tool.name, 'tool')}`
    : friendlyLabel ?? `Ran ${humanize(tool.name, 'tool')}`
  const status: ActivityStatus = tool.status === 'running'
    ? 'running'
    : tool.status === 'unresolved' ? 'unresolved' : 'completed'

  return (
    <details className="group/item">
      <summary className="flex cursor-pointer list-none items-center gap-2.5 rounded py-1.5 text-sm marker:hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
        <ActivityIcon kind="tool" />
        <span className="min-w-0 flex-1 text-content-secondary">{label}</span>
        <StatusDot status={status} />
      </summary>
      <div className="space-y-2 pb-2 pl-7 pr-3">
        <Payload label="Input" value={tool.input} />
        <Payload label="Result" value={tool.result} />
        {tool.status === 'unresolved' && !tool.result ? (
          <p className="text-xs leading-5 text-content-muted">The run ended before a result for this tool call was retained.</p>
        ) : null}
      </div>
    </details>
  )
}

function OutputActivity({ output, status }: { output: WorkflowOutputAttempt; status: ActivityStatus }) {
  const label = output.attempt === 1 ? 'Generated output' : `Generated output · attempt ${output.attempt}`
  return (
    <details className="group/item">
      <summary className="flex cursor-pointer list-none items-center gap-2.5 rounded py-1.5 text-sm marker:hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
        <ActivityIcon kind="output" />
        <span className="min-w-0 flex-1 text-content-secondary">{label}</span>
        <StatusDot status={status} />
      </summary>
      <div className="pb-2 pl-7 pr-3">
        <Payload label="Raw output" value={output.text} />
      </div>
    </details>
  )
}

function activityStatus(activity: WorkflowActivity, agentStatus: WorkflowAgent['status']): ActivityStatus {
  if (activity.kind === 'subagent_start') return 'running'
  if (activity.kind === 'subagent_end') return 'completed'
  if (activity.kind === 'text') return statusForAgent(agentStatus)
  if (activity.kind !== 'workflow_stage') return 'unknown'

  const status = activity.text?.split(';', 1)[0]?.trim().toLowerCase()
  if (status === 'started' || status === 'repair_started') return 'running'
  if (status === 'completed') return 'completed'
  if (status === 'failed') return 'failed'
  if (status === 'skipped') return 'skipped'
  return 'unknown'
}

function statusForAgent(status: WorkflowAgent['status']): ActivityStatus {
  if (status === 'running') return 'running'
  if (status === 'completed') return 'completed'
  if (status === 'failed') return 'failed'
  if (status === 'skipped') return 'skipped'
  return 'unknown'
}

function EventActivity({ activity, agentStatus }: { activity: WorkflowActivity; agentStatus: WorkflowAgent['status'] }) {
  const detail = activity.kind === 'workflow_stage' ? null : activity.text
  const status = activityStatus(activity, agentStatus)
  if (!detail) {
    return (
      <div className="flex items-center gap-2.5 py-1.5 text-sm">
        <ActivityIcon kind={activity.kind === 'text' ? 'output' : activity.kind} />
        <span className="min-w-0 flex-1 text-content-secondary">{eventLabel(activity)}</span>
        <StatusDot status={status} />
      </div>
    )
  }

  return (
    <details className="group/item">
      <summary className="flex cursor-pointer list-none items-center gap-2.5 rounded py-1.5 text-sm marker:hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
        <ActivityIcon kind={activity.kind === 'text' ? 'output' : activity.kind} />
        <span className="min-w-0 flex-1 text-content-secondary">{eventLabel(activity)}</span>
        <StatusDot status={status} />
      </summary>
      <div className="pb-2 pl-7 pr-3">
        <Payload label={activity.kind === 'text' ? 'Raw output' : 'Details'} value={detail} />
      </div>
    </details>
  )
}

function activityItems(agent: WorkflowAgent): ActivityItem[] {
  const hasConsolidatedOutput = agent.outputAttempts.length > 0
  const lifecycle = agent.activities
    .filter((activity) => (
      activity.kind !== 'tool_call'
      && activity.kind !== 'tool_result'
      && (activity.kind !== 'text' || !hasConsolidatedOutput)
    ))
    .map((activity): ActivityItem => ({
      id: activity.id,
      kind: 'event',
      timestamp: activity.ts,
      activity,
    }))
  const tools = agent.tools.map((tool): ActivityItem => ({
    id: tool.id,
    kind: 'tool',
    timestamp: tool.startedAt,
    tool,
  }))
  const outputs = agent.outputAttempts.map((output): ActivityItem => ({
    id: `output_${output.attempt}`,
    kind: 'output',
    timestamp: output.updatedAt,
    output,
  }))

  return [...lifecycle, ...tools, ...outputs].sort((left, right) => left.timestamp - right.timestamp)
}

function activitySummary(items: ActivityItem[], agent: WorkflowAgent): string {
  if (items.length === 0) return agent.status === 'running' ? 'Starting work' : 'No activity recorded'
  if (agent.team === 'research') return 'Research process'

  const hasTools = items.some((item) => item.kind === 'tool')
  const hasOutput = items.some((item) => item.kind === 'output' || item.kind === 'event' && item.activity.kind === 'text')
  const parts = [
    hasTools ? agent.status === 'running' ? 'Using research tools' : 'Used research tools' : null,
    hasOutput ? agent.status === 'running' ? 'Preparing results' : 'Prepared results' : null,
  ].filter((part): part is string => Boolean(part))

  if (parts.length > 0) return parts.join(', ')
  return agent.status === 'running' ? 'Coordinating work' : 'Work coordinated'
}

export function ActivityTimeline({ agent }: { agent: WorkflowAgent }) {
  const items = activityItems(agent)
  const isRunning = agent.status === 'running'
  const [open, setOpen] = useState(isRunning)
  const contentId = useId()

  return (
    <section>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={contentId}
        onClick={() => setOpen((current) => !current)}
        className="flex w-full items-center justify-between gap-2.5 rounded py-1.5 text-left text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
      >
        <div className="flex items-center gap-2.5">
          <ActivityIcon kind="workflow_stage" />
          <span className="text-sm font-medium text-content-secondary">{activitySummary(items, agent)}</span>
        </div>
        <DisclosureChevron flush expanded={open} />
      </button>
      <div className={`grid transition-[grid-template-rows] duration-200 ease-out motion-reduce:transition-none ${open ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}>
        <div
          id={contentId}
          aria-hidden={!open}
          inert={!open}
          className={`min-h-0 overflow-hidden transition-[opacity,transform] duration-200 ease-out motion-reduce:transition-none ${open ? 'translate-y-0 opacity-100' : 'pointer-events-none -translate-y-1 opacity-0'}`}
        >
          <div className="mt-1.5 space-y-0.5">
            {items.length > 0 ? (
              <div>
                {items.map((item) => {
                  if (item.kind === 'tool') return <ToolActivity key={item.id} tool={item.tool} />
                  if (item.kind === 'output') return <OutputActivity key={item.id} output={item.output} status={statusForAgent(agent.status)} />
                  return <EventActivity key={item.id} activity={item.activity} agentStatus={agent.status} />
                })}
              </div>
            ) : (
              <p className="py-1.5 pl-7 text-sm text-content-muted">Activity will appear here as work begins.</p>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}
