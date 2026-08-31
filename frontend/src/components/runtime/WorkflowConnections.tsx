import type { ReactNode } from 'react'

import type {
  RuntimeWorkflowViewModel,
  WorkflowAgent,
  WorkflowStatus,
} from '@/api/runtimeWorkflowTypes'
import { WorkflowHandoffNode } from './WorkflowHandoffNode'
import { WorkflowMapViewport } from './WorkflowMapViewport'
import { WorkflowNode } from './WorkflowNode'
import {
  createWorkflowFanoutLayout,
  WORKFLOW_NODE_GAP,
  WORKFLOW_NODE_WIDTH,
  WORKFLOW_PRIMARY_NODE_WIDTH,
  WORKFLOW_ROUTE_HEIGHT,
  workflowGraphWidth,
} from './workflowLayout'

interface WorkflowConnectionsProps {
  workflow: RuntimeWorkflowViewModel
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}

interface WorkflowGroup {
  id: string
  agents: WorkflowAgent[]
}

const TEAM_SURFACES: Partial<Record<WorkflowAgent['team'], string>> = {
  analyst: 'bg-team-analyst/85',
  research: 'bg-team-research/85',
  validation: 'bg-team-validation/85',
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

function Route({ d, status }: { d: string; status: WorkflowStatus }) {
  if (status === 'pending' || status === 'skipped') return null

  return (
    <path
      d={d}
      pathLength={1}
      className={status === 'running'
        ? 'workflow-route workflow-route-pulse stroke-warning'
        : `workflow-route ${routeTone(status)}`}
    />
  )
}

function PipelineConnector({ status, height = 40 }: { status: WorkflowStatus; height?: number }) {
  return (
    <div className="relative mx-auto w-8" style={{ height }} aria-hidden="true">
      <svg className="absolute inset-0 size-full overflow-visible" viewBox={`0 0 32 ${height}`}>
        <Route d={`M 16 0 L 16 ${height}`} status={status} />
      </svg>
    </div>
  )
}

function StageSpacing({ status, children }: { status: WorkflowStatus; children: ReactNode }) {
  return (
    <div className="relative mt-10">
      <div className="absolute -top-10 left-1/2 -translate-x-1/2" aria-hidden="true">
        <PipelineConnector status={status} height={40} />
      </div>
      {children}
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

function CenteredNode({
  agent,
  selectedAgentId,
  onSelectAgent,
}: {
  agent: WorkflowAgent
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}) {
  return (
    <div className="mx-auto" style={{ width: WORKFLOW_PRIMARY_NODE_WIDTH }}>
      <SelectableNode agent={agent} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
    </div>
  )
}

function Fanout({
  source,
  children,
  graphWidth,
  convergeStatus,
  selectedAgentId,
  onSelectAgent,
}: {
  source: WorkflowAgent
  children: WorkflowAgent[]
  graphWidth: number
  convergeStatus?: WorkflowStatus
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}) {
  const { routeForIndex, convergeRouteForIndex } = createWorkflowFanoutLayout(children.length, graphWidth)

  return (
    <div>
      <CenteredNode agent={source} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
      {children.length > 0 ? (
        <>
          <div className="relative pt-16">
            <svg
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-0 top-0 h-16 overflow-visible"
              viewBox={`0 0 ${graphWidth} ${WORKFLOW_ROUTE_HEIGHT}`}
              preserveAspectRatio="none"
            >
              {children.map((agent, index) => (
                <Route key={`fanout-${agent.id}`} d={routeForIndex(index)} status={agent.status} />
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
          {convergeStatus ? (
            <div className="relative h-16">
              <svg
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 size-full overflow-visible"
                viewBox={`0 0 ${graphWidth} ${WORKFLOW_ROUTE_HEIGHT}`}
                preserveAspectRatio="none"
              >
                {children.map((agent, index) => (
                  <Route
                    key={`converge-${agent.id}`}
                    d={convergeRouteForIndex(index)}
                    status={convergeStatus}
                  />
                ))}
              </svg>
            </div>
          ) : null}
        </>
      ) : null}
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
    <div>
      {agents.map((agent, index) => (
        <div key={agent.id}>
          {index > 0 ? <PipelineConnector status={agent.status} /> : null}
          <CenteredNode agent={agent} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
        </div>
      ))}
    </div>
  )
}

function TeamZone({
  label,
  agents,
  incomingStatus,
  outgoingStatus,
  children,
}: {
  label: string
  agents: WorkflowAgent[]
  incomingStatus: WorkflowStatus
  outgoingStatus?: WorkflowStatus
  children: ReactNode
}) {
  const status = groupStatus(agents)
  const completed = agents.filter((agent) => agent.status === 'completed').length
  const skipped = agents.filter((agent) => agent.status === 'skipped').length
  const teamSurface = TEAM_SURFACES[agents[0]?.team] ?? 'bg-surface-subtle/70'

  return (
    <section className={`relative overflow-hidden rounded-2xl ${teamSurface}`}>
      <header className="pointer-events-none absolute left-4 top-4 z-10 flex items-center gap-2" aria-label={`${label}: ${completed} complete`}>
        <span className={`size-2 rounded-full ${
          status === 'running' ? 'animate-pulse bg-primary'
            : status === 'failed' ? 'bg-danger'
              : status === 'completed' ? 'bg-success' : 'bg-content-subtle'
        }`} />
        <h3 className="text-[10px] font-semibold uppercase tracking-[0.12em] text-content-secondary">{label}</h3>
        <span className="text-[10px] text-content-muted">
          {completed} complete{skipped > 0 ? ` · ${skipped} skipped` : ''}
        </span>
      </header>
      <PipelineConnector status={incomingStatus} height={40} />
      {children}
      {outgoingStatus ? <PipelineConnector status={outgoingStatus} height={40} /> : <div className="h-10" aria-hidden="true" />}
    </section>
  )
}

function TeamContent({
  group,
  graphWidth,
  analystHandoffConnectionStatus,
  selectedAgentId,
  onSelectAgent,
}: {
  group: WorkflowGroup
  graphWidth: number
  analystHandoffConnectionStatus?: WorkflowStatus
  selectedAgentId: string
  onSelectAgent: (agentId: string) => void
}) {
  const team = group.agents[0]?.team
  if (team === 'analyst') {
    const planner = group.agents.find((agent) => agent.stage === 'analyst_selection') ?? group.agents[0]
    const specialists = group.agents.filter((agent) => agent.id !== planner?.id)
    return planner ? (
      <Fanout
        source={planner}
        children={specialists}
        graphWidth={graphWidth}
        convergeStatus={analystHandoffConnectionStatus}
        selectedAgentId={selectedAgentId}
        onSelectAgent={onSelectAgent}
      />
    ) : null
  }

  if (team === 'validation') {
    const experiment = group.agents.find((agent) => agent.id.includes('experiment'))
    const investigators = group.agents.filter((agent) => (
      agent.id.includes('performance') || agent.id.includes('risk') || agent.id.includes('robustness')
    ))
    const verdict = group.agents.find((agent) => agent.id.includes('verdict'))
    if (!experiment) {
      return <Stack agents={group.agents} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
    }

    return (
      <>
        <Fanout
          source={experiment}
          children={investigators}
          graphWidth={graphWidth}
          convergeStatus={verdict?.status}
          selectedAgentId={selectedAgentId}
          onSelectAgent={onSelectAgent}
        />
        {verdict ? (
          <>
            <PipelineConnector status={verdict.status} />
            <CenteredNode agent={verdict} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
          </>
        ) : null}
      </>
    )
  }

  return <Stack agents={group.agents} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
}

export function WorkflowConnections({
  workflow,
  selectedAgentId,
  onSelectAgent,
}: WorkflowConnectionsProps) {
  const root = workflow.agents.find((agent) => agent.id === workflow.rootAgentId)
  if (!root) return null

  const groups = new Map<string, WorkflowAgent[]>()
  for (const agent of workflow.agents) {
    if (agent.id === root.id) continue
    const group = groups.get(agent.groupId) ?? []
    group.push(agent)
    groups.set(agent.groupId, group)
  }

  const orderedGroups: WorkflowGroup[] = [...groups.entries()].map(([id, agents]) => ({ id, agents }))
  const graphWidth = workflowGraphWidth(orderedGroups.map(({ agents }) => {
    const team = agents[0]?.team
    if (team === 'analyst') return Math.max(agents.length - 1, 0)
    if (team === 'validation') {
      return agents.filter((agent) => (
        agent.id.includes('performance') || agent.id.includes('risk') || agent.id.includes('robustness')
      )).length
    }
    return 0
  }))
  const analystHandoff = workflow.agents.find((agent) => agent.team === 'handoff')
  const analystSpecialists = orderedGroups
    .filter((group) => group.agents[0]?.team === 'analyst')
    .flatMap((group) => group.agents)
    .filter((agent) => agent.stage !== 'analyst_selection')
  const analystTeamStarted = analystSpecialists.length > 0 && analystSpecialists.every((agent) => (
    agent.status !== 'pending'
  ))
  const analystHandoffConnectionStatus = analystHandoff
    ? analystTeamStarted ? analystHandoff.status : 'pending'
    : undefined
  const connectorStatus = (agent: WorkflowAgent): WorkflowStatus => (
    agent.team === 'handoff' ? analystHandoffConnectionStatus ?? agent.status : agent.status
  )

  return (
    <div className="h-full min-h-0">
      <WorkflowMapViewport graphWidth={graphWidth}>
        <div className="space-y-0">
          <CenteredNode agent={root} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
          {orderedGroups.map((group, index) => {
            const firstAgent = group.agents[0]
            if (!firstAgent) return null
            const team = firstAgent.team
            const incomingStatus = connectorStatus(firstAgent)
            const nextAgent = orderedGroups[index + 1]?.agents[0]
            const outgoingStatus = nextAgent ? connectorStatus(nextAgent) : undefined

            if (team === 'handoff') {
              return (
                <StageSpacing key={group.id} status={incomingStatus}>
                  <WorkflowHandoffNode
                    agent={firstAgent}
                    selected={selectedAgentId === firstAgent.id}
                    onSelect={onSelectAgent}
                  />
                </StageSpacing>
              )
            }

            if (team === 'campaign') {
              return (
                <StageSpacing key={group.id} status={incomingStatus}>
                  <CenteredNode agent={firstAgent} selectedAgentId={selectedAgentId} onSelectAgent={onSelectAgent} />
                </StageSpacing>
              )
            }

            return (
              <StageSpacing key={group.id} status={incomingStatus}>
                <TeamZone
                  label={firstAgent.groupLabel}
                  agents={group.agents}
                  incomingStatus={incomingStatus}
                  outgoingStatus={outgoingStatus}
                >
                  <TeamContent
                    group={group}
                    graphWidth={graphWidth}
                    analystHandoffConnectionStatus={analystHandoffConnectionStatus}
                    selectedAgentId={selectedAgentId}
                    onSelectAgent={onSelectAgent}
                  />
                </TeamZone>
              </StageSpacing>
            )
          })}
        </div>
      </WorkflowMapViewport>
    </div>
  )
}
