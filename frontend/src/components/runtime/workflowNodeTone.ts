import type { WorkflowStatus } from '@/api/runtimeWorkflowTypes'

export function workflowNodeTone(status: WorkflowStatus): string {
  if (status === 'running') return 'border-primary-border bg-primary-soft/60'
  if (status === 'completed') return 'border-success-border bg-success-soft/60'
  if (status === 'failed') return 'border-danger-border bg-danger-soft/60'
  if (status === 'skipped') return 'border-border-strong bg-surface-subtle'
  return 'border-border bg-surface'
}

export function workflowNodeAccent(status: WorkflowStatus): string {
  if (status === 'running') return 'border-primary-border bg-primary-soft text-primary'
  if (status === 'completed') return 'border-success-border bg-success-soft text-success'
  if (status === 'failed') return 'border-danger-border bg-danger-soft text-danger'
  if (status === 'skipped') return 'border-border-strong bg-surface-subtle text-content-muted'
  return 'border-border bg-surface-subtle text-content-muted'
}

export function workflowNodeStatusLabel(status: WorkflowStatus): string {
  if (status === 'running') return 'Running'
  if (status === 'completed') return 'Completed'
  if (status === 'failed') return 'Failed'
  if (status === 'skipped') return 'Skipped'
  return 'Pending'
}

export function workflowNodeStatusTextTone(status: WorkflowStatus): string {
  if (status === 'running') return 'text-primary'
  if (status === 'completed') return 'text-success'
  if (status === 'failed') return 'text-danger'
  return 'text-content-muted'
}
