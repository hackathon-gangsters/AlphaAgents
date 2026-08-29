import type { WorkflowAgent } from '@/api/runtimeWorkflowTypes'
import { WorkflowNode } from './WorkflowNode'
import {
  createWorkflowFanoutLayout,
  WORKFLOW_NODE_GAP,
  WORKFLOW_NODE_WIDTH,
  WORKFLOW_ROUTE_HEIGHT,
} from './workflowLayout'

interface WorkflowConnectionsProps {
  root: WorkflowAgent
  children: WorkflowAgent[]
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}

export function WorkflowConnections({
  root,
  children,
  selectedAgentId,
  onSelectAgent,
}: WorkflowConnectionsProps) {
  const { graphWidth, routeForIndex } = createWorkflowFanoutLayout(children.length)

  const routeTone = (agent: WorkflowAgent): string => {
    if (agent.status === 'completed') return 'stroke-success'
    if (agent.status === 'failed') return 'stroke-danger'
    return 'stroke-border-emphasis'
  }

  return (
    <div className="min-w-0">
      <div className="mx-auto w-full max-w-sm">
        <WorkflowNode agent={root} selected={selectedAgentId === root.id} onSelect={onSelectAgent} />
      </div>

      {children.length > 0 ? (
        <div className="overflow-x-auto pb-2">
          <div className="relative mx-auto pt-16" style={{ width: graphWidth }}>
            <svg
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-0 top-0 h-16 overflow-visible"
              viewBox={`0 0 ${graphWidth} ${WORKFLOW_ROUTE_HEIGHT}`}
              preserveAspectRatio="none"
            >
              {children.map((agent, index) => {
                const route = routeForIndex(index)
                return agent.status === 'running' ? (
                  <path
                    key={`route-${agent.id}`}
                    d={route}
                    pathLength={1}
                    className="workflow-route-flow stroke-primary"
                  />
                ) : (
                  <path
                    key={`route-${agent.id}`}
                    d={route}
                    pathLength={1}
                    className={`workflow-route ${routeTone(agent)}`}
                    style={{ animationDelay: `${index * 70}ms` }}
                  />
                )
              })}
            </svg>
            <div
              className="grid"
              style={{
                gridTemplateColumns: `repeat(${children.length}, ${WORKFLOW_NODE_WIDTH}px)`,
                gap: WORKFLOW_NODE_GAP,
              }}
            >
              {children.map((agent, index) => (
                <div
                  key={agent.id}
                  className="workflow-node-enter"
                  style={{ animationDelay: `${120 + index * 70}ms` }}
                >
                  <WorkflowNode
                    agent={agent}
                    selected={selectedAgentId === agent.id}
                    onSelect={onSelectAgent}
                  />
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : (
        <div className="mx-auto mt-5 flex w-fit items-center gap-2 text-xs text-content-muted">
          {root.status === 'running' ? (
            <span className="inline-block size-2 animate-pulse rounded-full bg-primary" />
          ) : null}
          <span>{root.status === 'pending' ? 'Waiting for execution to start' : 'Waiting for delegated agents'}</span>
        </div>
      )}
    </div>
  )
}
