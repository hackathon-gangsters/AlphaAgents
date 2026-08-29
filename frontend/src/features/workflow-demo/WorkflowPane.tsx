import { nodeById } from '@/features/workflow-demo/demoScenario'
import { WorkflowNodeCard } from '@/features/workflow-demo/WorkflowNodeCard'
import type { NodeRunState, WorkflowNode } from '@/features/workflow-demo/types'
import type { ReactNode } from 'react'

function nodesFor(ids: string[]): WorkflowNode[] {
  return ids.flatMap((id) => {
    const node = nodeById.get(id)
    return node ? [node] : []
  })
}

function hasStarted(state: NodeRunState | undefined): boolean {
  return Boolean(state && state.events.length > 0)
}

function hasStartedAny(ids: string[], states: Record<string, NodeRunState>): boolean {
  return ids.some((id) => hasStarted(states[id]))
}

function FlowConnector() {
  return <div className="demo-flow-connector" aria-hidden="true" />
}

function NodeList({
  ids,
  states,
  selectedNodeId,
  onSelect,
  className = '',
}: {
  ids: string[]
  states: Record<string, NodeRunState>
  selectedNodeId: string
  onSelect: (nodeId: string) => void
  className?: string
}) {
  const visibleNodes = nodesFor(ids).filter((node) => hasStarted(states[node.id]))

  if (visibleNodes.length === 0) return null

  return (
    <div className={className}>
      {visibleNodes.map((node) => (
        <WorkflowNodeCard
          key={node.id}
          node={node}
          state={states[node.id]}
          isSelected={selectedNodeId === node.id}
          onSelect={onSelect}
        />
      ))}
    </div>
  )
}

function TeamGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="demo-team-group">
      <header><h2>{title}</h2></header>
      <div className="demo-team-group__body">{children}</div>
    </section>
  )
}

export function WorkflowPane({
  states,
  selectedNodeId,
  onSelect,
}: {
  states: Record<string, NodeRunState>
  selectedNodeId: string
  onSelect: (nodeId: string) => void
}) {
  const analystIds = ['news_analyst', 'macro_analyst', 'fundamental_analyst', 'market_analyst', 'sentiment_analyst']
  const researchIds = ['thesis_researcher', 'strategy_researcher', 'strategy_preflight', 'discovery_backtests', 'strategy_selector']
  const investigatorIds = ['performance_investigator', 'risk_investigator', 'robustness_investigator']
  const analystTeamVisible = hasStartedAny(['research_planner', ...analystIds], states)
  const analystsVisible = hasStartedAny(analystIds, states)
  const researchTeamVisible = hasStartedAny(researchIds, states)
  const validationTeamVisible = hasStartedAny(['validation_experiment', ...investigatorIds, 'verdict_agent'], states)
  const investigatorsVisible = hasStartedAny(investigatorIds, states)
  const verdictVisible = hasStartedAny(['verdict_agent'], states)
  const campaignVisible = hasStartedAny(['campaign_summary', 'campaign_result'], states)

  return (
    <aside className="demo-workflow-pane" aria-label="Research workflow">
      <div className="demo-workflow-pane__header">
        <div>
          <p className="demo-eyebrow">Live prototype</p>
          <h1>Workflow</h1>
        </div>
        <div className="demo-status-legend" aria-label="Workflow status legend">
          <span><i className="demo-legend-dot demo-legend-dot--pending" />Pending</span>
          <span><i className="demo-legend-dot demo-legend-dot--running" />Running</span>
          <span><i className="demo-legend-dot demo-legend-dot--completed" />Complete</span>
          <span><i className="demo-legend-dot demo-legend-dot--warning" />Warning</span>
          <span><i className="demo-legend-dot demo-legend-dot--failed" />Failed</span>
        </div>
      </div>

      <div className="demo-flow">
        <NodeList ids={['user_idea']} states={states} selectedNodeId={selectedNodeId} onSelect={onSelect} />
        {analystTeamVisible && (
          <>
            <FlowConnector />
            <TeamGroup title="Analyst Team">
              <NodeList ids={['research_planner']} states={states} selectedNodeId={selectedNodeId} onSelect={onSelect} />
              {analystsVisible && <FlowConnector />}
              <NodeList
                ids={analystIds}
                states={states}
                selectedNodeId={selectedNodeId}
                onSelect={onSelect}
                className="demo-node-grid demo-node-grid--analysts"
              />
            </TeamGroup>
          </>
        )}
        {hasStartedAny(['evidence_bundle'], states) && (
          <>
            <FlowConnector />
            <NodeList ids={['evidence_bundle']} states={states} selectedNodeId={selectedNodeId} onSelect={onSelect} />
          </>
        )}
        {researchTeamVisible && (
          <>
            <FlowConnector />
            <TeamGroup title="Research Team">
              <NodeList ids={researchIds} states={states} selectedNodeId={selectedNodeId} onSelect={onSelect} className="demo-node-stack" />
            </TeamGroup>
          </>
        )}
        {validationTeamVisible && (
          <>
            <FlowConnector />
            <TeamGroup title="Validation Team">
              <NodeList ids={['validation_experiment']} states={states} selectedNodeId={selectedNodeId} onSelect={onSelect} />
              {investigatorsVisible && <FlowConnector />}
              <NodeList
                ids={investigatorIds}
                states={states}
                selectedNodeId={selectedNodeId}
                onSelect={onSelect}
                className="demo-node-grid demo-node-grid--investigators"
              />
              {verdictVisible && <FlowConnector />}
              <NodeList ids={['verdict_agent']} states={states} selectedNodeId={selectedNodeId} onSelect={onSelect} />
            </TeamGroup>
          </>
        )}
        {campaignVisible && (
          <>
            <FlowConnector />
            <NodeList ids={['campaign_summary', 'campaign_result']} states={states} selectedNodeId={selectedNodeId} onSelect={onSelect} className="demo-node-stack" />
          </>
        )}
      </div>
    </aside>
  )
}
