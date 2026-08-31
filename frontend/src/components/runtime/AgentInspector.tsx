import type { RuntimeWorkflowViewModel, WorkflowAgent } from '@/api/runtimeWorkflowTypes'
import { ActivityTimeline } from './ActivityTimeline'
import { WorkflowStatusBadge } from './WorkflowStatusBadge'
import { AnalystReportCard, StageSummary, WorkflowResultDetails, WorkflowStageArtifactDetails } from './WorkflowResultDetails'

interface AgentInspectorProps {
  workflow: RuntimeWorkflowViewModel
  agent: WorkflowAgent
}

function stateMessage(agent: WorkflowAgent): string {
  if (agent.status === 'pending') return 'Waiting for this stage to start.'
  if (agent.status === 'running') return 'This agent is still working. Results will appear here when they’re ready.'
  if (agent.status === 'skipped') return 'This stage wasn’t reached in this run.'
  if (agent.status === 'failed') return 'This stage couldn’t complete, so no result is available.'
  return 'This stage completed without a reportable result.'
}

function CompactFallback({ output, error }: { output: string | null; error: string | null }) {
  if (error) return <p className="whitespace-pre-wrap text-sm leading-6 text-danger">{error}</p>
  if (output) return <p className="whitespace-pre-wrap text-sm leading-6 text-content-secondary">{output}</p>
  return null
}

export function AgentInspector({ workflow, agent }: AgentInspectorProps) {
  const isRoot = agent.id === workflow.rootAgentId
  const output = isRoot ? workflow.result : agent.summary
  const error = isRoot ? workflow.error : agent.status === 'failed' ? agent.summary : null
  const hasObservedActivity = agent.activities.length > 0 || agent.tools.length > 0 || agent.outputAttempts.length > 0
  const hasValidatedOutcome = Boolean(
    agent.analystReport
    || agent.team === 'handoff'
    || (workflow.resultEnvelope && workflow.resultEnvelope.kind !== 'analyst_text')
    || agent.artifact,
  )
  const hasFallback = Boolean(error || output)

  return (
    <section className="h-full min-h-0 overflow-y-auto overscroll-contain bg-surface px-6 py-6 lg:px-8">
      <div className="mx-auto max-w-4xl space-y-5">
        <header className="flex items-start justify-between gap-4">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-primary">
              {agent.groupLabel}
            </p>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight text-content">{agent.displayName}</h2>
          </div>
          <WorkflowStatusBadge status={agent.status} />
        </header>

        {(hasObservedActivity || agent.status === 'running') ? <ActivityTimeline key={`${agent.id}:${agent.status}`} agent={agent} /> : null}

        {agent.analystReport ? (
          <AnalystReportCard
            reports={[agent.analystReport]}
            evidence={workflow.evidence}
            evidenceStatus={workflow.evidenceStatus}
            evidenceError={workflow.evidenceError}
          />
        ) : agent.team === 'handoff' ? (
          <StageSummary agent={agent} />
        ) : workflow.resultEnvelope && workflow.resultEnvelope.kind !== 'analyst_text' ? (
          <WorkflowResultDetails
            result={workflow.resultEnvelope}
            agent={agent}
            evidence={workflow.evidence}
            evidenceStatus={workflow.evidenceStatus}
            evidenceError={workflow.evidenceError}
          />
        ) : agent.artifact ? (
          <WorkflowStageArtifactDetails
            artifact={agent.artifact}
            agent={agent}
            agents={workflow.agents}
            evidence={workflow.evidence}
            evidenceStatus={workflow.evidenceStatus}
            evidenceError={workflow.evidenceError}
          />
        ) : hasFallback ? (
          <CompactFallback output={output} error={error} />
        ) : !hasValidatedOutcome ? (
          <p className="text-sm leading-6 text-content-muted">{stateMessage(agent)}</p>
        ) : null}
      </div>
    </section>
  )
}
