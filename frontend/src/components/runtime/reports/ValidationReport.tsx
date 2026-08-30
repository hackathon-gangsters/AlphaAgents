import type {
  CompiledEvidenceView,
  MarketDataSnapshotMetadata,
  ValidationRunResult,
} from '@/api/runtimeTypes'
import { Card } from '@/components/ui'
import {
  ClaimEvidenceDisclosure,
  ClaimEvidenceList,
  EvidenceValue,
  type ClaimEvidenceItem,
} from '../ClaimEvidenceList'
import { DisclosureSummary } from '../DisclosureSummary'
import {
  JsonDisclosure,
  Metric,
  ReferenceList,
  StatusPill,
  TextList,
} from './ReportPrimitives'
import { humanize } from './reportFormatters'

function verdictTone(outcome: string): 'success' | 'warning' | 'danger' | 'neutral' {
  if (outcome === 'SUPPORTED') return 'success'
  if (outcome === 'MIXED' || outcome === 'INSUFFICIENT_EVIDENCE') return 'warning'
  if (outcome === 'NOT_SUPPORTED') return 'danger'
  return 'neutral'
}

function SnapshotDetails({ snapshot }: { snapshot: MarketDataSnapshotMetadata }) {
  const request = snapshot.request
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Metric label="Provider" value={snapshot.provider} />
        <Metric label="Library" value={snapshot.provider_library_version} />
        <Metric label="Fetched at" value={snapshot.fetched_at} />
        <Metric label="Data hash" value={snapshot.data_hash} mono />
        <Metric label="Test start" value={request.test_start_date} />
        <Metric label="Test end" value={request.test_end_date} />
        <Metric label="Interval" value={request.interval} />
        <Metric label="Warmup" value={`${request.warmup_trading_days} trading days`} />
      </dl>
      <p className="rounded-lg border border-border bg-surface-subtle/60 p-3 text-xs leading-5 text-content-secondary">
        {request.date_selection_rationale}
      </p>
      <div className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full min-w-[44rem] text-left text-xs">
          <thead className="bg-surface-subtle text-content-muted">
            <tr>
              <th className="px-3 py-2.5 font-semibold">Symbol</th>
              <th className="px-3 py-2.5 font-semibold">Requested</th>
              <th className="px-3 py-2.5 font-semibold">Actual coverage</th>
              <th className="px-3 py-2.5 font-semibold">Rows</th>
              <th className="px-3 py-2.5 font-semibold">Test data</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {snapshot.coverage.map((coverage) => (
              <tr key={coverage.symbol}>
                <td className="px-3 py-2.5 font-mono font-semibold text-content">{coverage.symbol}</td>
                <td className="px-3 py-2.5 text-content-secondary">{coverage.requested_start_date} → {coverage.requested_end_date}</td>
                <td className="px-3 py-2.5 text-content-secondary">{coverage.actual_start_date ?? '—'} → {coverage.actual_end_date ?? '—'}</td>
                <td className="px-3 py-2.5 text-content-secondary">{coverage.observation_count}</td>
                <td className="px-3 py-2.5"><StatusPill tone={coverage.has_test_window_data ? 'success' : 'danger'}>{coverage.has_test_window_data ? 'Available' : 'Missing'}</StatusPill></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <Metric label="Auto adjust" value={request.auto_adjust ? 'Yes' : 'No'} />
        <Metric label="Actions" value={request.actions ? 'Yes' : 'No'} />
        <Metric label="Repair" value={request.repair ? 'Yes' : 'No'} />
        <Metric label="Pre/post" value={request.prepost ? 'Yes' : 'No'} />
        <Metric label="Requested provider" value={request.provider} />
      </dl>
      {snapshot.warnings.length > 0 ? (
        <div className="rounded-lg border border-warning-border bg-warning-soft p-4">
          <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-warning">Data warnings</p>
          <TextList items={snapshot.warnings} tone="warning" />
        </div>
      ) : null}
    </div>
  )
}

function EvidenceView({ view }: { view: CompiledEvidenceView }) {
  return (
    <details className="group overflow-hidden rounded-lg border border-border bg-surface">
      <DisclosureSummary
        className="px-4 py-3"
        trailing={<span className="text-[10px] text-content-muted">{view.conclusion_ids.length} citation(s)</span>}
      >
        <span className="min-w-0">
          <span className="mr-2 rounded bg-primary-soft px-2 py-0.5 font-mono text-[10px] font-semibold text-primary">
            {view.view_type}
          </span>
          <span className="break-all font-mono text-xs font-semibold text-content-secondary">{view.evidence_ref}</span>
        </span>
      </DisclosureSummary>
      <div className="border-t border-border p-4">
        <p className="mb-3 text-xs text-content-muted">Cited by: {view.conclusion_ids.join(', ') || 'none'}</p>
        <div className="max-h-80 overflow-auto rounded-lg bg-canvas p-3 text-xs leading-5 text-content-secondary">
          <EvidenceValue value={view.data} />
        </div>
      </div>
    </details>
  )
}

function evidenceItems(
  result: ValidationRunResult,
  references: string[],
): ClaimEvidenceItem[] {
  const viewsByReference = new Map(
    result.report.views.map((view) => [view.evidence_ref, view]),
  )
  return references.map((reference) => {
    const view = viewsByReference.get(reference)
    return {
      reference,
      data: view?.data,
      type: view?.view_type,
      relationship: 'cited',
      metadata: view ? {
        experiment_id: view.experiment_id,
        cited_by_conclusions: view.conclusion_ids,
      } : undefined,
    }
  })
}

export function ValidationReport({
  result,
  showCanonicalJson = true,
}: {
  result: ValidationRunResult
  showCanonicalJson?: boolean
}) {
  const { experiment, investigator_reports, verdict, report } = result

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-primary-border bg-primary-soft/60 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-primary">Validation verdict</p>
            <h4 className="mt-1 text-lg font-semibold text-content">{humanize(verdict.outcome)}</h4>
          </div>
          <StatusPill tone={verdictTone(verdict.outcome)}>{humanize(experiment.status)}</StatusPill>
        </div>
        <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-content-secondary">{verdict.reasoning}</p>
        <dl className="mt-4 grid gap-3 border-t border-primary-border pt-4 sm:grid-cols-2">
          <div>
            <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Conclusion references</dt>
            <dd className="mt-2"><ReferenceList items={verdict.conclusion_refs} /></dd>
          </div>
          <div>
            <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Evidence references</dt>
            <dd className="mt-2"><ReferenceList items={verdict.evidence_refs} /></dd>
          </div>
        </dl>
        {verdict.limitations.length > 0 ? (
          <div className="mt-4 rounded-lg border border-warning-border bg-warning-soft p-3">
            <p className="mb-2 text-xs font-semibold text-warning">Verdict limitations</p>
            <TextList items={verdict.limitations} tone="warning" />
          </div>
        ) : null}
      </section>

      <section className="rounded-xl border border-border p-4">
        <h4 className="text-sm font-semibold text-content">Experiment and provenance</h4>
        <dl className="mt-3 grid grid-cols-2 gap-2">
          <Metric label="Experiment" value={experiment.experiment_id} mono />
          <Metric label="Hypothesis" value={experiment.hypothesis_id} mono />
          <Metric label="Specification hash" value={experiment.spec_hash} mono />
          <Metric label="Evidence views" value={report.views.length} />
        </dl>
        {experiment.failure ? (
          <div className="mt-4 rounded-lg border border-danger-border bg-danger-soft p-4 text-sm text-danger">
            <p className="font-semibold">{humanize(experiment.failure.stage)} · {experiment.failure.error_type}</p>
            <p className="mt-1 leading-6">{experiment.failure.message}</p>
          </div>
        ) : null}
        {experiment.data_snapshot ? (
          <div className="mt-4 border-t border-border pt-4">
            <SnapshotDetails snapshot={experiment.data_snapshot} />
          </div>
        ) : <p className="mt-4 text-sm text-content-muted">No completed market-data snapshot.</p>}
        {experiment.evidence ? (
          <div className="mt-4">
            <JsonDisclosure title="Canonical experiment evidence" value={experiment.evidence} />
          </div>
        ) : null}
      </section>

      <section className="rounded-xl border border-border p-4">
        <div className="flex items-center justify-between gap-3">
          <h4 className="text-sm font-semibold text-content">Investigator conclusions</h4>
          <span className="text-xs text-content-muted">{investigator_reports.length} report(s)</span>
        </div>
        {investigator_reports.length > 0 ? (
          <div className="mt-3 grid gap-3">
            {investigator_reports.map((investigator) => (
              <section key={investigator.investigator} className="rounded-lg border border-border bg-surface-subtle/50 p-4">
                <h5 className="text-xs font-semibold uppercase tracking-wide text-primary">
                  {humanize(investigator.investigator)} investigator
                </h5>
                <div className="mt-3">
                  <ClaimEvidenceList
                    claims={investigator.conclusions.map((conclusion) => ({
                      id: conclusion.conclusion_id,
                      text: conclusion.text,
                      evidence: evidenceItems(result, conclusion.evidence_refs),
                    }))}
                  />
                </div>
              </section>
            ))}
          </div>
        ) : <p className="mt-3 text-sm text-content-muted">No investigator reports were produced.</p>}
      </section>

      <section className="rounded-xl border border-border p-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h4 className="text-sm font-semibold text-content">Compiled evidence</h4>
            <p className="mt-1 text-xs leading-5 text-content-muted">Canonical evidence views cited by the investigator conclusions.</p>
          </div>
          <span className="font-mono text-[10px] text-content-muted">{report.experiment_id}</span>
        </div>
        <div className="mt-3 space-y-2">
          {report.views.length > 0
            ? report.views.map((view) => <EvidenceView key={view.evidence_ref} view={view} />)
            : <p className="text-sm text-content-muted">No compiled evidence views.</p>}
        </div>
      </section>

      {showCanonicalJson ? <JsonDisclosure title="Canonical validation result JSON" value={result} /> : null}
    </div>
  )
}

export function ValidationReportCard({ result }: { result: ValidationRunResult }) {
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">Validation report</h3>
      </div>
      <div className="p-5"><ValidationReport result={result} /></div>
    </Card>
  )
}

export function ValidationExperimentCard({ result }: { result: ValidationRunResult }) {
  const { experiment } = result
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">Validation experiment</h3>
        <StatusPill tone={experiment.status === 'completed' ? 'success' : 'warning'}>
          {humanize(experiment.status)}
        </StatusPill>
      </div>
      <div className="space-y-4 p-5">
        <dl className="grid grid-cols-2 gap-2">
          <Metric label="Experiment" value={experiment.experiment_id} mono />
          <Metric label="Hypothesis" value={experiment.hypothesis_id} mono />
          <Metric label="Specification hash" value={experiment.spec_hash} mono />
          <Metric label="Evidence views" value={result.report.views.length} />
        </dl>
        {experiment.failure ? (
          <div className="rounded-lg border border-danger-border bg-danger-soft p-4 text-sm text-danger">
            <p className="font-semibold">{humanize(experiment.failure.stage)} · {experiment.failure.error_type}</p>
            <p className="mt-1 leading-6">{experiment.failure.message}</p>
          </div>
        ) : null}
        {experiment.data_snapshot
          ? <SnapshotDetails snapshot={experiment.data_snapshot} />
          : <p className="text-sm text-content-muted">No completed market-data snapshot.</p>}
        {experiment.evidence ? <JsonDisclosure title="Canonical experiment evidence" value={experiment.evidence} /> : null}
        <JsonDisclosure title="Canonical experiment JSON" value={experiment} />
      </div>
    </Card>
  )
}

export function ValidationInvestigatorCard({
  result,
  investigator,
}: {
  result: ValidationRunResult
  investigator: string
}) {
  const investigatorReport = result.investigator_reports.find(
    (item) => item.investigator === investigator,
  )

  if (!investigatorReport) {
    return (
      <Card className="p-5">
        <p className="text-sm text-content-muted">No {humanize(investigator)} investigator report was produced.</p>
      </Card>
    )
  }

  const evidenceRefs = new Set(
    investigatorReport.conclusions.flatMap((conclusion) => conclusion.evidence_refs),
  )
  const relevantViews = result.report.views.filter((view) => evidenceRefs.has(view.evidence_ref))

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-primary">Validation investigator</p>
          <h3 className="mt-1 text-sm font-semibold text-content">{humanize(investigator)} report</h3>
        </div>
        <span className="text-xs text-content-muted">
          {investigatorReport.conclusions.length} conclusion(s) · {relevantViews.length} evidence view(s)
        </span>
      </div>
      <div className="space-y-5 p-5">
        {investigatorReport.conclusions.length > 0 ? (
          <ClaimEvidenceList
            claims={investigatorReport.conclusions.map((conclusion) => ({
              id: conclusion.conclusion_id,
              text: conclusion.text,
              evidence: evidenceItems(result, conclusion.evidence_refs),
            }))}
          />
        ) : <p className="text-sm text-content-muted">This investigator returned no conclusions.</p>}

        <JsonDisclosure title="Canonical investigator report JSON" value={investigatorReport} />
      </div>
    </Card>
  )
}

export function ValidationVerdictCard({ result }: { result: ValidationRunResult }) {
  const { experiment, verdict } = result
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">Research Judge verdict</h3>
      </div>
      <div className="space-y-4 p-5">
        <section className="rounded-xl border border-primary-border bg-primary-soft/60 p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-primary">Outcome</p>
              <h4 className="mt-1 text-lg font-semibold text-content">{humanize(verdict.outcome)}</h4>
            </div>
            <StatusPill tone={verdictTone(verdict.outcome)}>{humanize(experiment.status)}</StatusPill>
          </div>
          <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-content-secondary">{verdict.reasoning}</p>
          <ClaimEvidenceDisclosure evidence={evidenceItems(result, verdict.evidence_refs)} />
        </section>
        <div className="rounded-lg border border-border p-3">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Based on investigator conclusions</p>
          <div className="mt-2"><ReferenceList items={verdict.conclusion_refs} /></div>
        </div>
        {verdict.limitations.length > 0 ? (
          <div className="rounded-lg border border-warning-border bg-warning-soft p-4">
            <p className="mb-2 text-xs font-semibold text-warning">Verdict limitations</p>
            <TextList items={verdict.limitations} tone="warning" />
          </div>
        ) : null}
        <JsonDisclosure title="Canonical verdict JSON" value={verdict} />
      </div>
    </Card>
  )
}
