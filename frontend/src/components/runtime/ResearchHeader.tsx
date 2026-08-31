import type { ReactNode } from 'react'
import { Button } from '@/components/ui'
import type { WorkflowStatus } from '@/api/runtimeWorkflowTypes'
import { WorkflowStatusBadge } from './WorkflowStatusBadge'

interface ResearchHeaderProps {
  status?: WorkflowStatus
  onHome: () => void
  onNewRun?: () => void
  actions?: ReactNode
}

export function ResearchHeader({ status, onHome, onNewRun, actions }: ResearchHeaderProps) {
  return (
    <header className="flex h-16 shrink-0 items-center justify-between border-b border-border bg-surface px-6">
      <button
        type="button"
        onClick={onHome}
        className="text-base font-bold tracking-tight text-primary transition hover:text-primary-hover"
      >
        Alpha Agents
      </button>
      <div className="flex items-center gap-3">
        {actions}
        {status ? <WorkflowStatusBadge status={status} /> : null}
        {onNewRun ? (
          <Button variant="secondary" size="sm" onClick={onNewRun}>
            New run
          </Button>
        ) : null}
      </div>
    </header>
  )
}
