import type { WorkflowStatus } from '@/api/runtimeWorkflowTypes'
import { Badge } from '@/components/ui'

const STATUS_TONE = {
  pending: 'neutral',
  running: 'primary',
  completed: 'success',
  failed: 'danger',
  skipped: 'neutral',
} as const

const STATUS_LABEL = {
  pending: 'Pending',
  running: 'Running',
  completed: 'Completed',
  failed: 'Failed',
  skipped: 'Skipped',
} as const

export function WorkflowStatusBadge({ status }: { status: WorkflowStatus }) {
  return (
    <Badge tone={STATUS_TONE[status]}>
      {status === 'running' ? (
        <span className="mr-1.5 inline-block size-1.5 animate-pulse rounded-full bg-primary" />
      ) : null}
      {STATUS_LABEL[status]}
    </Badge>
  )
}
