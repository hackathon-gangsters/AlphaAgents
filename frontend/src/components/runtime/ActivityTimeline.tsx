import type { WorkflowActivity } from '@/api/runtimeWorkflowTypes'
import { DisclosureSummary } from './DisclosureSummary'

const ACTIVITY_LABEL = {
  subagent_start: 'Agent start',
  subagent_end: 'Agent complete',
  tool_call: 'Tool call',
  tool_result: 'Tool result',
  text: 'Output',
  workflow_stage: 'Workflow stage',
} as const

const ACTIVITY_TONE = {
  subagent_start: 'bg-primary-soft text-primary',
  subagent_end: 'bg-success-soft text-success',
  tool_call: 'bg-warning-soft text-warning',
  tool_result: 'bg-success-soft text-success',
  text: 'bg-surface-subtle text-content-secondary',
  workflow_stage: 'bg-primary-soft text-primary',
} as const

function elapsed(seconds: number): string {
  return `${seconds.toFixed(1)}s`
}

export function ActivityTimeline({ activities }: { activities: WorkflowActivity[] }) {
  return (
    <details className="group overflow-hidden rounded-xl border border-border bg-surface shadow-card">
      <DisclosureSummary className="px-5 py-4">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold text-content">Raw activity</h3>
          <span className="rounded-full bg-surface-subtle px-2 py-0.5 text-[10px] font-semibold text-content-muted">
            {activities.length}
          </span>
        </div>
      </DisclosureSummary>
      <div className="border-t border-border">
        {activities.length > 0 ? (
          <div className="divide-y divide-border px-5">
            {activities.map((activity) => (
              <div key={activity.id} className="grid grid-cols-[3rem_minmax(0,1fr)] gap-3 py-3.5 text-sm">
                <span className="pt-0.5 font-mono text-[11px] text-content-muted">{elapsed(activity.elapsedSeconds)}</span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${ACTIVITY_TONE[activity.kind]}`}>
                      {ACTIVITY_LABEL[activity.kind]}
                    </span>
                    {activity.name ? <span className="font-mono text-xs font-medium text-content-secondary">{activity.name}</span> : null}
                  </div>
                  {activity.text ? (
                    <p className="mt-2 max-h-32 overflow-auto whitespace-pre-wrap break-words font-mono text-xs leading-5 text-content-muted">
                      {activity.text}
                    </p>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="px-5 py-6 text-sm text-content-muted">No observable activity has been reported yet.</p>
        )}
      </div>
    </details>
  )
}
