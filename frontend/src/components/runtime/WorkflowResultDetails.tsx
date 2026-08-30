import type {
  AnalystBundleResult,
  AnalystOutput,
  BacktestMetrics,
  JobResultEnvelope,
  ResearchCampaignResult,
  StrategyFamilySpec,
  ValidationRunResult,
} from '@/api/runtimeTypes'
import type {
  WorkflowAgent,
  WorkflowEvidenceRecord,
  WorkflowEvidenceStatus,
} from '@/api/runtimeWorkflowTypes'
import { Card } from '@/components/ui'
import {
  ClaimEvidenceDisclosure,
  ClaimEvidenceList,
  EvidenceValue,
  type ClaimEvidenceItem,
} from './ClaimEvidenceList'
import { DisclosureSummary } from './DisclosureSummary'
import { ResearchCampaignReport } from './reports/ResearchCampaignReport'
import { TextList } from './reports/ReportPrimitives'
import {
  ValidationExperimentCard,
  ValidationInvestigatorCard,
  ValidationReportCard,
  ValidationVerdictCard,
} from './reports/ValidationReport'

function Metric({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg border border-border bg-surface-subtle/60 px-3 py-3">
      <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">{label}</dt>
      <dd className="mt-1 break-words text-sm font-semibold text-content">{value}</dd>
    </div>
  )
}

function EmptyResult({ children }: { children: string }) {
  return <p className="text-sm leading-6 text-content-muted">{children}</p>
}

export function StageSummary({ agent }: { agent: WorkflowAgent }) {
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">Stage result</h3>
      </div>
      <div className="p-5">
        <p className="whitespace-pre-wrap text-sm leading-6 text-content-secondary">
          {agent.summary ?? 'No stage-level summary was retained.'}
        </p>
        {agent.team === 'analyst' && !agent.analystReport ? (
          <p className="mt-3 text-xs leading-5 text-content-muted">
            No structured Analyst output was found in the currently loaded trace.
          </p>
        ) : null}
        {agent.team === 'handoff' && agent.handoffPayload ? (
          <details className="group mt-4 overflow-hidden rounded-lg border border-border bg-canvas">
            <DisclosureSummary className="px-3 py-2.5">
              <span className="text-xs font-semibold text-content-secondary">
                View adapted Research input
              </span>
            </DisclosureSummary>
            <div className="border-t border-border p-3">
              <EvidenceValue value={agent.handoffPayload} />
            </div>
          </details>
        ) : agent.team === 'handoff' && agent.status === 'completed' ? (
          <p className="mt-3 text-xs leading-5 text-content-muted">
            The adapted Research input was not found in the currently loaded trace.
          </p>
        ) : null}
      </div>
    </Card>
  )
}

function Metrics({ metrics }: { metrics: BacktestMetrics }) {
  return (
    <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      <Metric label="Return" value={`${metrics.total_return_pct.toFixed(2)}%`} />
      <Metric label="Sharpe" value={metrics.sharpe_ratio.toFixed(2)} />
      <Metric label="Max drawdown" value={`${metrics.max_drawdown_pct.toFixed(2)}%`} />
      <Metric label="Trades" value={metrics.num_trades} />
    </dl>
  )
}

function analystKey(value: string): string {
  return value.trim().toLowerCase().replace(/_analyst$/, '').replace(/_research$/, '')
}

function missingEvidenceMessage(
  status: WorkflowEvidenceStatus,
  error: string | null,
): string {
  if (status === 'loading') return 'Evidence is still being collected for this run.'
  if (status === 'error') {
    return error
      ? `Stored evidence could not be loaded: ${error}`
      : 'Stored evidence could not be loaded for this run.'
  }
  return 'No stored payload was returned for this reference. This can happen for an older run or when evidence collection was unavailable.'
}

function evidenceItem(
  reference: string,
  evidence: WorkflowEvidenceRecord[],
  relationship: ClaimEvidenceItem['relationship'] = 'cited',
  status: WorkflowEvidenceStatus = 'ready',
  error: string | null = null,
): ClaimEvidenceItem {
  const record = evidence.find((item) => item.evidenceId === reference)
  return {
    reference,
    data: record?.data,
    type: record ? 'stored evidence' : undefined,
    observationEndDate: record?.observationEndDate,
    relationship,
    unavailableMessage: record ? undefined : missingEvidenceMessage(status, error),
  }
}

function analystEvidenceItem(
  finding: AnalystOutput['findings'][number],
  evidence: WorkflowEvidenceRecord[],
  status: WorkflowEvidenceStatus,
  error: string | null,
): ClaimEvidenceItem {
  const item = evidenceItem(finding.evidence_id, evidence, 'cited', status, error)
  if (!item.data || Array.isArray(item.data) || typeof item.data !== 'object') return item

  const entries = Object.entries(item.data).filter(
    ([key, value]) => key !== 'claim' || value !== finding.claim,
  )
  if (entries.length === 0) {
    return {
      ...item,
      data: undefined,
      unavailableMessage: 'The evidence record was retrieved, but it contains only the claim text and no supporting source payload.',
    }
  }
  return { ...item, data: Object.fromEntries(entries) }
}

export function AnalystReportCard({
  reports,
  evidence = [],
  evidenceStatus = 'ready',
  evidenceError = null,
}: {
  reports: AnalystOutput[]
  evidence?: WorkflowEvidenceRecord[]
  evidenceStatus?: WorkflowEvidenceStatus
  evidenceError?: string | null
}) {
  const findingCount = reports.reduce((count, report) => count + report.findings.length, 0)
  const resolvedCount = reports.reduce(
    (count, report) => count + report.findings.filter(
      (finding) => evidence.some((record) => record.evidenceId === finding.evidence_id),
    ).length,
    0,
  )
  const evidenceLabel = evidenceStatus === 'loading'
    ? 'Loading stored evidence…'
    : evidenceStatus === 'error'
      ? 'Stored evidence unavailable'
      : `${resolvedCount}/${findingCount} stored records`

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">Analyst evidence</h3>
        <span className={`text-xs ${evidenceStatus === 'error' ? 'text-warning' : 'text-content-muted'}`}>{evidenceLabel}</span>
      </div>
      <div className="space-y-5 p-5">
        {reports.length === 0 ? <EmptyResult>No structured Analyst report is attached to this stage.</EmptyResult> : null}
        {reports.map((report) => (
          <article key={report.analyst}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-sm font-semibold capitalize text-content">{report.analyst.replaceAll('_', ' ')}</h4>
              <span className="text-xs text-content-muted">
                {report.findings.length} finding(s) · {report.limitations.length} limitation(s)
              </span>
            </div>
            <div className="mt-3">
              <ClaimEvidenceList
                claims={report.findings.map((finding) => ({
                  id: finding.evidence_id,
                  text: finding.claim,
                  evidence: [analystEvidenceItem(finding, evidence, evidenceStatus, evidenceError)],
                }))}
                emptyMessage="No evidence findings were returned."
              />
            </div>
            {report.limitations.length > 0 ? (
              <div className="mt-3 rounded-lg border border-warning-border bg-warning-soft p-3">
                <p className="mb-2 text-xs font-semibold text-warning">Limitations</p>
                <TextList items={report.limitations} tone="warning" />
              </div>
            ) : null}
          </article>
        ))}
      </div>
    </Card>
  )
}

function AnalystReport({
  bundle,
  agent,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  bundle: AnalystBundleResult
  agent: WorkflowAgent
  evidence: WorkflowEvidenceRecord[]
  evidenceStatus: WorkflowEvidenceStatus
  evidenceError: string | null
}) {
  const key = analystKey(agent.stage)
  const reports = agent.team === 'analyst' && agent.stage !== 'analyst_selection'
    ? bundle.analyst_reports.filter((report) => analystKey(report.analyst) === key)
    : bundle.analyst_reports

  return (
    <AnalystReportCard
      reports={reports}
      evidence={evidence}
      evidenceStatus={evidenceStatus}
      evidenceError={evidenceError}
    />
  )
}

function ValidationStageDetails({
  result,
  agent,
}: {
  result: ValidationRunResult
  agent: WorkflowAgent
}) {
  if (agent.stage === 'performance_investigator' || agent.id.includes('validation_performance')) {
    return <ValidationInvestigatorCard result={result} investigator="performance" />
  }
  if (agent.stage === 'risk_investigator' || agent.id.includes('validation_risk')) {
    return <ValidationInvestigatorCard result={result} investigator="risk" />
  }
  if (agent.stage === 'robustness_investigator' || agent.id.includes('validation_robustness')) {
    return <ValidationInvestigatorCard result={result} investigator="robustness" />
  }
  if (agent.stage === 'finalist_validation' || agent.id.includes('validation_experiment')) {
    return <ValidationExperimentCard result={result} />
  }
  if (agent.stage === 'verdict' || agent.id.includes('validation_verdict')) {
    return <ValidationVerdictCard result={result} />
  }
  return <ValidationReportCard result={result} />
}

function ThesisDetails({
  campaign,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  campaign: ResearchCampaignResult
  evidence: WorkflowEvidenceRecord[]
  evidenceStatus: WorkflowEvidenceStatus
  evidenceError: string | null
}) {
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4"><h3 className="text-sm font-semibold text-content">Research theses</h3></div>
      <div className="grid gap-3 p-5">
        {campaign.theses.length === 0 ? <EmptyResult>No thesis passed the evidence boundary.</EmptyResult> : null}
        {campaign.theses.map((thesis) => (
          <article key={thesis.thesis_id} className="rounded-lg border border-border p-4">
            <span className="font-mono text-[10px] font-semibold text-primary">{thesis.thesis_id}</span>
            <h4 className="mt-1 text-sm font-semibold text-content">{thesis.claim}</h4>
            <p className="mt-2 text-sm leading-6 text-content-secondary">{thesis.rationale}</p>
            <ClaimEvidenceDisclosure
              evidence={[
                ...thesis.supporting_evidence.map((reference) => evidenceItem(reference, evidence, 'supporting', evidenceStatus, evidenceError)),
                ...thesis.conflicting_evidence.map((reference) => evidenceItem(reference, evidence, 'conflicting', evidenceStatus, evidenceError)),
              ]}
            />
            <details className="group mt-3 overflow-hidden rounded-lg border border-border bg-canvas">
              <DisclosureSummary className="px-3 py-2.5">
                <span className="text-xs font-semibold text-content-secondary">
                  Falsification criteria ({thesis.falsification_criteria.length})
                </span>
              </DisclosureSummary>
              <div className="border-t border-border p-3">
                <TextList items={thesis.falsification_criteria} />
              </div>
            </details>
          </article>
        ))}
      </div>
    </Card>
  )
}

function StrategyFamilyDetails({
  family,
  campaign,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  family: StrategyFamilySpec
  campaign: ResearchCampaignResult
  evidence: WorkflowEvidenceRecord[]
  evidenceStatus: WorkflowEvidenceStatus
  evidenceError: string | null
}) {
  const thesis = campaign.theses.find((item) => item.thesis_id === family.thesis_id)
  const references = thesis
    ? [
        ...thesis.supporting_evidence.map((reference) => evidenceItem(reference, evidence, 'supporting', evidenceStatus, evidenceError)),
        ...thesis.conflicting_evidence.map((reference) => evidenceItem(reference, evidence, 'conflicting', evidenceStatus, evidenceError)),
      ]
    : []

  return (
    <article className="rounded-lg border border-border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-mono text-xs font-semibold text-primary">{family.family_id}</h4>
        <span className="text-xs text-content-muted">{family.universe.join(', ')} · {family.benchmark}</span>
      </div>
      <p className="mt-2 text-sm leading-6 text-content-secondary">{family.rationale}</p>
      <ClaimEvidenceDisclosure
        evidence={references}
        emptyMessage="No thesis evidence is linked to this strategy family."
      />
      <div className="mt-3 flex flex-wrap gap-2">
        {family.parameter_sets.map((set) => (
          <span key={set.parameter_set_id} className="rounded-full bg-primary-soft px-2.5 py-1 text-xs font-semibold text-primary">
            {set.parameter_set_id}
          </span>
        ))}
      </div>
      <details className="group mt-3 overflow-hidden rounded-lg border border-border bg-canvas">
        <DisclosureSummary className="px-3 py-2.5">
          <span className="text-xs font-semibold text-content-secondary">Strategy rules and source</span>
        </DisclosureSummary>
        <div className="border-t border-border p-3">
          <p className="text-xs leading-5 text-content-secondary">{family.entry_rule} Exit: {family.exit_rule}</p>
          <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-content p-3 font-mono text-xs leading-5 text-surface">{family.strategy_code}</pre>
        </div>
      </details>
    </article>
  )
}

function StrategyDetails({
  campaign,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  campaign: ResearchCampaignResult
  evidence: WorkflowEvidenceRecord[]
  evidenceStatus: WorkflowEvidenceStatus
  evidenceError: string | null
}) {
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4"><h3 className="text-sm font-semibold text-content">Strategy families</h3></div>
      <div className="space-y-3 p-5">
        {campaign.strategy_families.length === 0 ? <EmptyResult>No strategy family passed preflight.</EmptyResult> : null}
        {campaign.strategy_families.map((family) => (
          <StrategyFamilyDetails
            key={family.family_id}
            family={family}
            campaign={campaign}
            evidence={evidence}
            evidenceStatus={evidenceStatus}
            evidenceError={evidenceError}
          />
        ))}
      </div>
    </Card>
  )
}

function DiscoveryDetails({ campaign }: { campaign: ResearchCampaignResult }) {
  const discovery = campaign.discovery
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4"><h3 className="text-sm font-semibold text-content">Discovery results</h3></div>
      <div className="space-y-3 p-5">
        {!discovery ? <EmptyResult>The campaign stopped before discovery.</EmptyResult> : null}
        {discovery?.failure ? <p className="rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger">{discovery.failure.message}</p> : null}
        {discovery?.candidates.map((candidate) => (
          <article key={candidate.candidate_id} className="rounded-lg border border-border p-4">
            <div className="flex items-center justify-between gap-2">
              <h4 className="font-mono text-xs font-semibold text-content">{candidate.candidate_id}</h4>
              <span className="text-xs font-semibold text-content-muted">{candidate.status}</span>
            </div>
            {candidate.baseline ? <div className="mt-3"><Metrics metrics={candidate.baseline.metrics} /></div> : null}
            {candidate.eligibility_failures.length > 0 ? (
              <p className="mt-3 text-xs leading-5 text-warning">{candidate.eligibility_failures.join(' · ')}</p>
            ) : null}
          </article>
        ))}
      </div>
    </Card>
  )
}

function SelectionDetails({ campaign }: { campaign: ResearchCampaignResult }) {
  const diagnosticEvidence = (reference: string): ClaimEvidenceItem => {
    const match = /^diagnostics\.([^.]+)\.([^.]+)$/.exec(reference)
    const diagnostic = match
      ? campaign.discovery?.diagnostics.find((item) => item.candidate_id === match[1])
      : undefined
    const field = match?.[2]
    const value = diagnostic && field && field in diagnostic
      ? diagnostic[field as keyof typeof diagnostic]
      : undefined
    return {
      reference,
      data: value === undefined ? undefined : { [field ?? 'value']: value },
      relationship: 'cited',
    }
  }

  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4"><h3 className="text-sm font-semibold text-content">Selected validation baselines</h3></div>
      <div className="space-y-3 p-5">
        {!campaign.selection || campaign.selection.selections.length === 0
          ? <EmptyResult>No eligible finalist was selected.</EmptyResult>
          : campaign.selection.selections.map((selection) => (
            <article key={selection.candidate_id} className="rounded-lg border border-border p-4">
              <h4 className="font-mono text-xs font-semibold text-primary">{selection.candidate_id}</h4>
              {selection.reasons.map((reason, index) => (
                <article key={`${selection.candidate_id}-${index}`} className="mt-3 rounded-lg border border-border bg-surface-subtle/40 p-3">
                  <span className="font-mono text-[10px] font-semibold text-primary">reason_{index + 1}</span>
                  <p className="mt-2 text-sm leading-6 text-content-secondary">{reason.text}</p>
                  <ClaimEvidenceDisclosure evidence={reason.evidence_refs.map(diagnosticEvidence)} />
                </article>
              ))}
            </article>
          ))}
      </div>
    </Card>
  )
}

function CampaignStageDetails({
  campaign,
  agent,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  campaign: ResearchCampaignResult
  agent: WorkflowAgent
  evidence: WorkflowEvidenceRecord[]
  evidenceStatus: WorkflowEvidenceStatus
  evidenceError: string | null
}) {
  if (agent.team === 'analyst') {
    return agent.analystReport
      ? (
          <AnalystReportCard
            reports={[agent.analystReport]}
            evidence={evidence}
            evidenceStatus={evidenceStatus}
            evidenceError={evidenceError}
          />
        )
      : <StageSummary agent={agent} />
  }
  if (agent.team === 'handoff') return <StageSummary agent={agent} />
  if (agent.stage === 'thesis_researcher') {
    return (
      <ThesisDetails
        campaign={campaign}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    )
  }
  if (agent.stage === 'strategy_researcher' || agent.stage === 'strategy_preflight') {
    return (
      <StrategyDetails
        campaign={campaign}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    )
  }
  if (agent.stage === 'discovery_backtests') return <DiscoveryDetails campaign={campaign} />
  if (agent.stage === 'strategy_selector') return <SelectionDetails campaign={campaign} />
  if (agent.team === 'validation') {
    const validation = agent.executionId
      ? campaign.validations.find((item) => item.hypothesis_id === agent.executionId)?.result
      : campaign.validations.length === 1 ? campaign.validations[0]?.result : undefined
    return validation ? <ValidationStageDetails result={validation} agent={agent} /> : <StageSummary agent={agent} />
  }
  return <ResearchCampaignReport campaign={campaign} />
}

export function WorkflowResultDetails({
  result,
  agent,
  evidence = [],
  evidenceStatus = 'ready',
  evidenceError = null,
}: {
  result: JobResultEnvelope
  agent: WorkflowAgent
  evidence?: WorkflowEvidenceRecord[]
  evidenceStatus?: WorkflowEvidenceStatus
  evidenceError?: string | null
}) {
  if (result.kind === 'analyst_text') return null
  if (result.kind === 'analyst_bundle') {
    return (
      <AnalystReport
        bundle={result.payload}
        agent={agent}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    )
  }
  if (result.kind === 'validation_run') return <ValidationStageDetails result={result.payload} agent={agent} />
  return (
    <CampaignStageDetails
      campaign={result.payload}
      agent={agent}
      evidence={evidence}
      evidenceStatus={evidenceStatus}
      evidenceError={evidenceError}
    />
  )
}
