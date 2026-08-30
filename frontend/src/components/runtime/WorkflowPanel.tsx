import type { RuntimeJob } from '@/api/runtimeTypes'
import type { RuntimeWorkflowViewModel } from '@/api/runtimeWorkflowTypes'
import { RunSelector } from './RunSelector'
import { WorkflowConnections } from './WorkflowConnections'
import { WorkflowStatusBadge } from './WorkflowStatusBadge'

interface WorkflowPanelProps {
  workflow: RuntimeWorkflowViewModel
  jobs: RuntimeJob[]
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
  onSelectRun: (jobId: string) => void
  onNewRun: () => void
}

export function WorkflowPanel({
  workflow,
  jobs,
  selectedAgentId,
  onSelectAgent,
  onSelectRun,
  onNewRun,
}: WorkflowPanelProps) {
  return (
    <section className="flex h-full min-h-0 flex-col border-b border-border bg-canvas lg:border-b-0">
      <div className="flex items-start gap-3 border-b border-border px-5 py-3">
        <RunSelector
          jobs={jobs}
          selectedJobId={workflow.id}
          onSelect={onSelectRun}
          onNewRun={onNewRun}
          trigger="icon"
        />
        <p className="min-w-0 flex-1 pt-1 text-sm font-medium leading-5 text-content-secondary">
          {workflow.question}
        </p>
        <div className="shrink-0 pt-0.5">
          <WorkflowStatusBadge status={workflow.status} />
        </div>
      </div>
      <div className="min-h-0 min-w-0 flex-1 overflow-hidden">
        <WorkflowConnections
          workflow={workflow}
          selectedAgentId={selectedAgentId}
          onSelectAgent={onSelectAgent}
        />
      </div>
    </section>
  )
}
