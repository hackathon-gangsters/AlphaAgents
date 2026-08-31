import type { ReactNode } from 'react'

import type {
  RuntimeWorkflowViewModel,
  WorkflowAgent,
  WorkflowStatus,
} from '@/api/runtimeWorkflowTypes'
import type { StrategyResearchResult, StrategySelection } from '@/api/runtimeTypes'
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

function validationStrategyLabel(
  workflow: RuntimeWorkflowViewModel,
  group: WorkflowGroup,
  index: number,
): string {
  const executionId = group.agents[0]?.executionId
  if (!executionId) return `Strategy ${index + 1}`

  const campaign = workflow.resultEnvelope?.kind === 'research_campaign'
    ? workflow.resultEnvelope.payload
    : undefined
  const selectionArtifact = workflow.agents.find((agent) => agent.stage === 'strategy_selector')?.artifact
  const progressiveSelection = selectionArtifact?.kind === 'strategy_selection'
    ? selectionArtifact.payload as StrategySelection
    : undefined
  const strategyArtifact = workflow.agents.find((agent) => agent.stage === 'strategy_researcher')?.artifact
  const progressiveFamilies = strategyArtifact?.kind === 'strategy_research_result'
    ? (strategyArtifact.payload as StrategyResearchResult).families
    : []
  const familyId = campaign?.finalists.find((finalist) => (
    finalist.hypothesis.hypothesis_id === executionId
  ))?.discovery_lineage.family_id
    ?? campaign?.selection?.selections.find((selection) => selection.candidate_id === executionId)?.family_id
    ?? progressiveSelection?.selections.find((selection) => selection.candidate_id === executionId)?.family_id
  const family = campaign?.strategy_families.find((item) => item.family_id === familyId)
    ?? progressiveFamilies.find((item) => item.family_id === familyId)

  return family?.signal_description || `Strategy ${index + 1}`
}

function statusIndicatorClass(status: WorkflowStatus): string {
  if (status === 'running') return 'bg-warning animate-pulse'
  if (status === 'failed') return 'bg-danger'
  if (status === 'completed') return 'bg-success'
  return 'bg-content-subtle'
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
      <div className="absolute inset-x-0 -top-10" aria-hidden="true">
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
                    status={agent.status === 'skipped' ? 'skipped' : convergeStatus}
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
  validationTeams,
  activeValidationTeamId,
  onSelectValidationTeam,
  children,
}: {
  label: string
  agents: WorkflowAgent[]
  incomingStatus: WorkflowStatus
  outgoingStatus?: WorkflowStatus
  validationTeams?: Array<{ group: WorkflowGroup; label: string }>
  activeValidationTeamId?: string
  onSelectValidationTeam?: (group: WorkflowGroup) => void
  children: ReactNode
}) {
  const status = groupStatus(agents)
  const completed = agents.filter((agent) => agent.status === 'completed').length
  const skipped = agents.filter((agent) => agent.status === 'skipped').length
  const teamSurface = TEAM_SURFACES[agents[0]?.team] ?? 'bg-surface-subtle/70'

  return (
    <section className={`relative overflow-hidden rounded-2xl ${teamSurface}`}>
      <header className="absolute left-4 top-4 z-10 flex items-center gap-2" aria-label={`${label}: ${completed} complete`}>
        {validationTeams?.map(({ group, label: strategyLabel }, index) => {
          const teamStatus = groupStatus(group.agents)
          const selected = group.id === activeValidationTeamId
          return (
            <button
              key={group.id}
              type="button"
              aria-pressed={selected}
              aria-label={`Show validation team ${index + 1}: ${strategyLabel}. ${teamStatus}.`}
              className={`relative flex size-7 items-center justify-center rounded-sm border text-xs font-semibold tabular-nums transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-team-validation ${
                selected
                  ? 'border-primary bg-primary text-white'
                  : 'border-border bg-surface/80 text-content-secondary hover:border-primary hover:text-content'
              }`}
              onClick={() => onSelectValidationTeam?.(group)}
            >
              {index + 1}
              <span className={`absolute -right-0.5 -top-0.5 size-1.5 rounded-full ring-1 ring-team-validation ${statusIndicatorClass(teamStatus)}`} aria-hidden="true" />
            </button>
          )
        })}
        <span className={`size-2 rounded-full ${
          status === 'running' ? 'animate-pulse bg-primary'
            : status === 'failed' ? 'bg-danger'
              : status === 'completed' ? 'bg-success' : 'bg-content-subtle'
        }`} />
        <h3 className="text-[10px] font-semibold uppercase tracking-[0.12em] text-content-secondary">{label}</h3>
        {validationTeams ? (
          <span className="max-w-44 truncate text-[10px] text-content-muted">
            {validationTeams.find(({ group }) => group.id === activeValidationTeamId)?.label}
          </span>
        ) : null}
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
  const validationGroups = orderedGroups.filter((group) => group.agents[0]?.team === 'validation')
  const selectedValidationGroup = validationGroups.find((group) => (
    group.agents.some((agent) => agent.id === selectedAgentId)
  ))
  const runningValidationGroup = [...validationGroups]
    .reverse()
    .find((group) => groupStatus(group.agents) === 'running')
  const activeValidationGroup = selectedValidationGroup ?? runningValidationGroup ?? validationGroups[0]
  const hasFinalistValidationGroups = validationGroups.length > 0 && validationGroups.every((group) => (
    Boolean(group.agents[0]?.executionId)
  ))
  const displayedGroups = hasFinalistValidationGroups && activeValidationGroup
    ? orderedGroups.flatMap((group, index) => {
      if (group.agents[0]?.team !== 'validation') return [group]
      return index === orderedGroups.findIndex((candidate) => candidate.agents[0]?.team === 'validation')
        ? [activeValidationGroup]
        : []
    })
    : orderedGroups
  const validationTeams = hasFinalistValidationGroups
    ? validationGroups.map((group, index) => ({
      group,
      label: validationStrategyLabel(workflow, group, index),
    }))
    : undefined
  const graphWidth = workflowGraphWidth(displayedGroups.map(({ agents }) => {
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
  const analystSpecialists = displayedGroups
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
          {displayedGroups.map((group, index) => {
            const firstAgent = group.agents[0]
            if (!firstAgent) return null
            const team = firstAgent.team
            const incomingStatus = connectorStatus(firstAgent)
            const nextAgent = displayedGroups[index + 1]?.agents[0]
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
                  label={team === 'validation' && validationTeams ? 'Validation Team' : firstAgent.groupLabel}
                  agents={group.agents}
                  incomingStatus={incomingStatus}
                  outgoingStatus={outgoingStatus}
                  validationTeams={team === 'validation' ? validationTeams : undefined}
                  activeValidationTeamId={team === 'validation' ? activeValidationGroup?.id : undefined}
                  onSelectValidationTeam={team === 'validation'
                    ? (validationGroup) => {
                      const entryAgent = validationGroup.agents.find((agent) => agent.stage === 'finalist_validation')
                        ?? validationGroup.agents[0]
                      if (entryAgent) onSelectAgent(entryAgent.id)
                    }
                    : undefined}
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
