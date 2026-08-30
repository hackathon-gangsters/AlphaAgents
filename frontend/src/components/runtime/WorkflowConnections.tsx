import { useLayoutEffect, useRef } from 'react'

import type {
  RuntimeWorkflowViewModel,
  WorkflowAgent,
  WorkflowStatus,
} from '@/api/runtimeWorkflowTypes'
import { WorkflowHandoffNode } from './WorkflowHandoffNode'
import { WorkflowNode } from './WorkflowNode'
import {
  createWorkflowFanoutLayout,
  WORKFLOW_NODE_GAP,
  WORKFLOW_NODE_WIDTH,
  WORKFLOW_ROUTE_HEIGHT,
} from './workflowLayout'

interface WorkflowConnectionsProps {
  workflow: RuntimeWorkflowViewModel
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}

function groupStatus(agents: WorkflowAgent[]): WorkflowStatus {
  if (agents.some((agent) => agent.status === 'running')) return 'running'
  if (agents.some((agent) => agent.status === 'failed')) return 'failed'
  if (agents.every((agent) => agent.status === 'skipped')) return 'skipped'
  if (agents.every((agent) => agent.status === 'completed' || agent.status === 'skipped')) return 'completed'
  return 'pending'
}

function routeTone(status: WorkflowStatus): string {
  if (status === 'completed') return 'stroke-success'
  if (status === 'failed') return 'stroke-danger'
  return 'stroke-border-emphasis'
}

function PipelineConnector({ status }: { status: WorkflowStatus }) {
  return (
    <div className="relative mx-auto h-10 w-8" aria-hidden="true">
      <svg className="absolute inset-0 size-full overflow-visible" viewBox="0 0 32 40">
        <path
          d="M 16 0 L 16 40"
          pathLength={1}
          className={status === 'running'
            ? 'workflow-route-flow stroke-primary'
            : `workflow-route ${routeTone(status)}`}
        />
      </svg>
    </div>
  )
}

function SelectableNode({
  agent,
  selectedAgentId,
  onSelectAgent,
  className = '',
}: {
  agent: WorkflowAgent
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
  className?: string
}) {
  return (
    <div className={`workflow-node-enter ${className}`}>
      <WorkflowNode
        agent={agent}
        selected={selectedAgentId === agent.id}
        onSelect={onSelectAgent}
      />
    </div>
  )
}

function Fanout({
  source,
  children,
  selectedAgentId,
  onSelectAgent,
}: {
  source: WorkflowAgent
  children: WorkflowAgent[]
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}) {
  const { graphWidth, routeForIndex } = createWorkflowFanoutLayout(children.length)
  const scrollRef = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    const viewport = scrollRef.current
    if (!viewport) return

    const centerGraph = () => {
      viewport.scrollLeft = Math.max((viewport.scrollWidth - viewport.clientWidth) / 2, 0)
    }
    centerGraph()

    const observer = new ResizeObserver(centerGraph)
    observer.observe(viewport)
    return () => observer.disconnect()
  }, [graphWidth])

  return (
    <div ref={scrollRef} className="overflow-x-auto pb-2">
      <div className="mx-auto" style={{ width: graphWidth }}>
        <div className="mx-auto w-full max-w-sm">
          <SelectableNode agent={source} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
        </div>
        {children.length > 0 ? (
          <div className="relative pt-16">
            <svg
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-0 top-0 h-16 overflow-visible"
              viewBox={`0 0 ${graphWidth} ${WORKFLOW_ROUTE_HEIGHT}`}
              preserveAspectRatio="none"
            >
              {children.map((agent, index) => (
                <path
                  key={`route-${agent.id}`}
                  d={routeForIndex(index)}
                  pathLength={1}
                  className={agent.status === 'running'
                    ? 'workflow-route-flow stroke-primary'
                    : `workflow-route ${routeTone(agent.status)}`}
                  style={agent.status === 'running' ? undefined : { animationDelay: `${index * 70}ms` }}
                />
              ))}
            </svg>
            <div
              className="grid"
              style={{
                gridTemplateColumns: `repeat(${children.length}, ${WORKFLOW_NODE_WIDTH}px)`,
                gap: WORKFLOW_NODE_GAP,
                justifyContent: 'center',
              }}
            >
              {children.map((agent) => (
                <SelectableNode
                  key={agent.id}
                  agent={agent}
                  selectedAgentId={selectedAgentId}
                  onSelectAgent={onSelectAgent}
                  className="h-full"
                />
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  )
}

function Stack({
  agents,
  selectedAgentId,
  onSelectAgent,
}: {
  agents: WorkflowAgent[]
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}) {
  return (
    <div className="mx-auto w-full max-w-sm">
      {agents.map((agent, index) => (
        <div key={agent.id}>
          {index > 0 ? <PipelineConnector status={agent.status} /> : null}
          <SelectableNode agent={agent} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
        </div>
      ))}
    </div>
  )
}

function TeamGroup({
  label,
  agents,
  selectedAgentId,
  onSelectAgent,
}: {
  label: string
  agents: WorkflowAgent[]
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}) {
  const team = agents[0]?.team
  const status = groupStatus(agents)
  const completed = agents.filter((agent) => agent.status === 'completed').length
  const skipped = agents.filter((agent) => agent.status === 'skipped').length

  let content
  if (team === 'analyst') {
    const planner = agents.find((agent) => agent.stage === 'analyst_selection') ?? agents[0]
    const specialists = agents.filter((agent) => agent.id !== planner?.id)
    content = planner ? (
      <Fanout
        source={planner}
        children={specialists}
        selectedAgentId={selectedAgentId}
        onSelectAgent={onSelectAgent}
      />
    ) : null
  } else if (team === 'validation') {
    const experiment = agents.find((agent) => agent.id.includes('experiment'))
    const investigators = agents.filter((agent) =>
      agent.id.includes('performance') || agent.id.includes('risk') || agent.id.includes('robustness'))
    const verdict = agents.find((agent) => agent.id.includes('verdict'))
    content = experiment ? (
      <>
        <Fanout
          source={experiment}
          children={investigators}
          selectedAgentId={selectedAgentId}
          onSelectAgent={onSelectAgent}
        />
        {verdict ? (
          <>
            <PipelineConnector status={verdict.status} />
            <div className="mx-auto w-full max-w-sm">
              <SelectableNode agent={verdict} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
            </div>
          </>
        ) : null}
      </>
    ) : null
  } else {
    content = (
      <Stack agents={agents} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
    )
  }

  return (
    <section className="overflow-hidden rounded-2xl border border-border bg-surface-subtle/50">
      <header className="flex items-center justify-between gap-3 border-b border-border bg-surface px-4 py-3">
        <div className="flex items-center gap-2">
          <span className={`size-2 rounded-full ${
            status === 'running' ? 'animate-pulse bg-primary'
              : status === 'failed' ? 'bg-danger'
                : status === 'completed' ? 'bg-success' : 'bg-content-subtle'
          }`} />
          <h3 className="text-xs font-semibold uppercase tracking-[0.12em] text-content-secondary">{label}</h3>
        </div>
        <span className="text-[11px] text-content-muted">
          {completed} complete{skipped > 0 ? ` · ${skipped} skipped` : ''}
        </span>
      </header>
      <div className="px-4 py-5">{content}</div>
    </section>
  )
}

export function WorkflowConnections({
  workflow,
  selectedAgentId,
  onSelectAgent,
}: WorkflowConnectionsProps) {
  const root = workflow.agents.find((agent) => agent.id === workflow.rootAgentId)!
  const groups = new Map<string, WorkflowAgent[]>()

  for (const agent of workflow.agents) {
    if (agent.id === root.id) continue
    const group = groups.get(agent.groupId) ?? []
    group.push(agent)
    groups.set(agent.groupId, group)
  }

  return (
    <div className="min-w-0">
      <div className="mx-auto w-full max-w-sm">
        <WorkflowNode agent={root} selected={selectedAgentId === root.id} onSelect={onSelectAgent} />
      </div>
      {[...groups.entries()].map(([groupId, agents]) => (
        <div key={groupId}>
          <PipelineConnector status={groupStatus(agents)} />
          {agents[0]?.team === 'handoff' ? (
            <WorkflowHandoffNode
              agent={agents[0]}
              selected={selectedAgentId === agents[0].id}
              onSelect={onSelectAgent}
            />
          ) : (
            <TeamGroup
              label={agents[0]?.groupLabel ?? groupId}
              agents={agents}
              selectedAgentId={selectedAgentId}
              onSelectAgent={onSelectAgent}
            />
          )}
        </div>
      ))}
    </div>
  )
}
