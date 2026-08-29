import type { RuntimeJob } from '@/api/runtimeTypes'
import type { RuntimeWorkflowViewModel } from '@/api/runtimeWorkflowTypes'
import { RunSelector } from './RunSelector'
import { WorkflowConnections } from './WorkflowConnections'

interface WorkflowPanelProps {
  workflow: RuntimeWorkflowViewModel
  jobs: RuntimeJob[]
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
  onSelectRun: (jobId: string) => void
}

export function WorkflowPanel({
  workflow,
  jobs,
  selectedAgentId,
  onSelectAgent,
  onSelectRun,
}: WorkflowPanelProps) {
  const root = workflow.agents.find((agent) => agent.id === workflow.rootAgentId)!
  const children = workflow.agents.filter((agent) => agent.parentId === root.id)

  return (
    <section className="flex h-full min-h-0 flex-col border-r border-border bg-canvas">
      <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-4">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-primary">Live workflow</p>
          <h2 className="mt-1 text-lg font-semibold tracking-tight text-content">Agent execution</h2>
        </div>
        <RunSelector jobs={jobs} selectedJobId={workflow.id} onSelect={onSelectRun} align="right" />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-6">
        <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px] text-content-muted">
          <span className="inline-flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-content-subtle" />Pending</span>
          <span className="inline-flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-primary" />Running</span>
          <span className="inline-flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-success" />Completed</span>
          <span className="inline-flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-danger" />Failed</span>
        </div>
        <WorkflowConnections
          root={root}
          children={children}
          selectedAgentId={selectedAgentId}
          onSelectAgent={onSelectAgent}
        />
      </div>
    </section>
  )
}
