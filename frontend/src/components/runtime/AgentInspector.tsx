import type { RuntimeWorkflowViewModel, WorkflowAgent } from '@/api/runtimeWorkflowTypes'
import { ActivityTimeline } from './ActivityTimeline'
import { AgentEvidenceSummary } from './AgentEvidenceSummary'
import { AgentOutput } from './AgentOutput'
import { DisclosureSummary } from './DisclosureSummary'
import { ToolCalls } from './ToolCalls'
import { WorkflowStatusBadge } from './WorkflowStatusBadge'
import { AnalystReportCard, StageSummary, WorkflowResultDetails, WorkflowStageArtifactDetails } from './WorkflowResultDetails'

function durationLabel(seconds?: number): string {
  if (seconds === undefined) return 'In progress'
  if (seconds < 10) return `${seconds.toFixed(1)} seconds`
  return `${Math.round(seconds)} seconds`
}

function summary(
  agent: WorkflowAgent,
  isRoot: boolean,
): string {
  if (agent.status === 'pending') return 'The job is queued and waiting to begin.'
  if (agent.status === 'running') return 'Execution is in progress. New activity will appear as it is reported.'
  if (agent.status === 'failed') return 'Execution stopped before a summary was produced.'
  if (agent.status === 'skipped') {
    return agent.summary ?? 'This stage was not reached before the campaign ended.'
  }
  if (isRoot) return 'The research workflow is complete. Review the final synthesis and the supporting execution record below.'
  if (agent.analystReport) {
    const { findings, limitations } = agent.analystReport
    return `${agent.displayName} returned ${findings.length} evidence ${findings.length === 1 ? 'finding' : 'findings'} and ${limitations.length} ${limitations.length === 1 ? 'limitation' : 'limitations'}.`
  }
  if (agent.team === 'analyst' && !agent.summary) {
    return 'This Analyst stage completed, but no structured output was found in the currently loaded trace.'
  }
  return `${agent.displayName} completed its assignment with ${agent.tools.length} tool ${agent.tools.length === 1 ? 'call' : 'calls'}. Review its report and supporting evidence below.`
}

interface AgentInspectorProps {
  workflow: RuntimeWorkflowViewModel
  agent: WorkflowAgent
}

function LiveStageOutput({ agent }: { agent: WorkflowAgent }) {
  if (agent.outputAttempts.length === 0) return null
  return (
    <section className="overflow-hidden rounded-xl border border-border bg-surface-subtle/60">
      <div className="border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">Live generation output</h3>
        <p className="mt-1 text-xs text-content-muted">Raw Antigravity output; a validated stage card replaces it when the response is accepted.</p>
      </div>
      <div className="space-y-4 p-5">
        {agent.outputAttempts.map((attempt) => (
          <article key={attempt.attempt} className="overflow-hidden rounded-lg border border-border bg-canvas">
            <p className="border-b border-border px-3 py-2 font-mono text-[10px] font-semibold uppercase tracking-wide text-content-muted">Attempt {attempt.attempt}</p>
            <pre className="max-h-[32rem] overflow-auto whitespace-pre-wrap break-words p-3 font-mono text-xs leading-5 text-content-secondary">{attempt.text}</pre>
          </article>
        ))}
      </div>
    </section>
  )
}

export function AgentInspector({ workflow, agent }: AgentInspectorProps) {
  const isRoot = agent.id === workflow.rootAgentId
  const isCampaignReport = isRoot && workflow.resultEnvelope?.kind === 'research_campaign'
  const output = isRoot ? workflow.result : agent.summary
  const error = isRoot ? workflow.error : agent.status === 'failed' ? agent.summary : null
  const newestOutput = agent.outputAttempts.at(-1)
  const showLiveOutput = Boolean(
    newestOutput && (!agent.artifact || agent.status === 'running' && newestOutput.updatedAt > agent.artifact.ts),
  )

  return (
    <section className="h-full min-h-0 overflow-y-auto overscroll-contain bg-surface px-6 py-6 lg:px-8">
      <div className="mx-auto max-w-4xl space-y-5">
        <header className="flex items-start justify-between gap-4">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-primary">
              {agent.groupLabel}
            </p>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight text-content">{agent.displayName}</h2>
            <p className="mt-2 text-sm text-content-muted">
              {agent.description}
            </p>
          </div>
          <WorkflowStatusBadge status={agent.status} />
        </header>

        <details className="group overflow-hidden rounded-xl border border-border bg-surface-subtle/60">
          <DisclosureSummary className="px-5 py-4">
            <h3 className="text-sm font-semibold text-content">Run summary</h3>
          </DisclosureSummary>
          <div className="border-t border-border px-5 py-4">
            <p className="whitespace-pre-wrap text-sm leading-6 text-content-secondary">{summary(agent, isRoot)}</p>
            <dl className="mt-5 grid grid-cols-3 gap-4 border-t border-border pt-4">
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Kind</dt>
                <dd className="mt-1 text-sm font-semibold text-content">{agent.kind}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Duration</dt>
                <dd className="mt-1 text-sm font-semibold text-content">{durationLabel(agent.durationSeconds)}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Tool calls</dt>
                <dd className="mt-1 text-sm font-semibold text-content">{agent.tools.length}</dd>
              </div>
            </dl>
          </div>
        </details>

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
        ) : showLiveOutput ? (
          <LiveStageOutput agent={agent} />
        ) : agent.artifact ? (
          <WorkflowStageArtifactDetails
            artifact={agent.artifact}
            agent={agent}
            agents={workflow.agents}
            evidence={workflow.evidence}
            evidenceStatus={workflow.evidenceStatus}
            evidenceError={workflow.evidenceError}
          />
        ) : (
          <AgentOutput
            title={isRoot ? 'Final synthesis' : 'Stage output'}
            output={output}
            error={error}
            running={agent.status === 'running' || agent.status === 'pending'}
          />
        )}
        {!isCampaignReport ? <AgentEvidenceSummary tools={agent.tools} /> : null}
        <ToolCalls tools={agent.tools} />
        <ActivityTimeline activities={agent.activities} />
      </div>
    </section>
  )
}
