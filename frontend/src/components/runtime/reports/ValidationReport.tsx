import { lazy, Suspense, useMemo } from 'react'
import type {
  CompiledEvidenceView,
  InvestigatorReport,
  MarketDataSnapshotMetadata,
  ProgressiveValidationExperiment,
  RuntimeChartView,
  ValidationPerformanceMetrics,
  ValidationRiskMetrics,
  ValidationRunResult,
  ValidationVerdict,
} from '@/api/runtimeTypes'
import { buildEvidenceChartModel } from '../evidenceChartModel'
import {
  ClaimEvidenceDisclosure,
  ClaimEvidenceList,
  EvidenceValue,
  type ClaimEvidenceItem,
} from '../ClaimEvidenceList'
import { DisclosureSummary } from '../DisclosureSummary'
import { evidenceContextLabel, evidenceTitle } from '../evidencePresentation'
import {
  JsonDisclosure,
  Metric,
  ReferenceList,
  StatusPill,
  TextList,
} from './ReportPrimitives'
import { formatNumber, formatPercent } from './reportFormatters'

const LazyEvidenceChart = lazy(() => import('../EvidenceChart').then((module) => ({
  default: module.EvidenceChart,
})))

function verdictTone(outcome: string): 'success' | 'warning' | 'danger' | 'neutral' {
  if (outcome === 'SUPPORTED') return 'success'
  if (outcome === 'MIXED' || outcome === 'INSUFFICIENT_EVIDENCE') return 'warning'
  if (outcome === 'NOT_SUPPORTED') return 'danger'
  return 'neutral'
}

function readableLabel(value: string): string {
  const label = value
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/[_-]+/g, ' ')
    .toLowerCase()
    .trim()
  return `${label.slice(0, 1).toUpperCase()}${label.slice(1)}`
}

function compactWarnings(...groups: Array<string[] | undefined>): string[] {
  return [...new Set(groups.flatMap((items) => items ?? []))]
}

function formatProfitFactor(value: number | 'infinity'): string {
  return value === 'infinity' ? '∞' : formatNumber(value)
}

function SnapshotDetails({
  snapshot,
  showTechnicalDetails = true,
}: {
  snapshot: MarketDataSnapshotMetadata
  showTechnicalDetails?: boolean
}) {
  const request = snapshot.request
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Metric label="Provider" value={snapshot.provider} />
        <Metric label="Data retrieved" value={snapshot.fetched_at} />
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
      </dl>
      {showTechnicalDetails ? (
        <JsonDisclosure
          title="Technical details: data request"
          value={{
            provider_library_version: snapshot.provider_library_version,
            data_hash: snapshot.data_hash,
            request,
          }}
        />
      ) : null}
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
        trailing={<span className="text-[10px] text-content-muted">{view.conclusion_ids.length} {view.conclusion_ids.length === 1 ? 'citation' : 'citations'}</span>}
      >
        <span className="min-w-0">
          <span className="text-xs font-semibold text-content-secondary">{evidenceTitle(view.evidence_ref, evidenceContextLabel(view.evidence_ref, view.view_type))}</span>
        </span>
      </DisclosureSummary>
      <div className="border-t border-border p-4">
        <p className="mb-3 text-xs text-content-muted">Used in {view.conclusion_ids.length} {view.conclusion_ids.length === 1 ? 'conclusion' : 'conclusions'}.</p>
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
  return evidenceItemsFromViews(result.report.views, references)
}

function evidenceItemsFromViews(
  views: CompiledEvidenceView[],
  references: string[],
): ClaimEvidenceItem[] {
  const viewsByReference = new Map(views.map((view) => [view.evidence_ref, view]))
  return references.map((reference) => {
    const view = viewsByReference.get(reference)
    return {
      reference,
      data: view?.data,
      type: view?.view_type,
      sourceHint: 'Backtest results',
      contextLabel: view ? evidenceContextLabel(view.evidence_ref, view.view_type) : 'Backtest results',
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
            <h4 className="mt-1 text-lg font-semibold text-content">{readableLabel(verdict.outcome)}</h4>
          </div>
          <StatusPill tone={verdictTone(verdict.outcome)}>{readableLabel(experiment.status)}</StatusPill>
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
        <h4 className="text-sm font-semibold text-content">Test setup and data</h4>
        <dl className="mt-3 grid grid-cols-2 gap-2">
          <Metric label="Test status" value={readableLabel(experiment.status)} />
          <Metric label="Supporting views" value={report.views.length} />
        </dl>
        {experiment.failure ? (
          <div className="mt-4 rounded-lg border border-danger-border bg-danger-soft p-4 text-sm text-danger">
            <p className="font-semibold">{readableLabel(experiment.failure.stage)} · {readableLabel(experiment.failure.error_type)}</p>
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
            <JsonDisclosure title="Technical details: test evidence" value={experiment.evidence} />
          </div>
        ) : null}
      </section>

      <section className="rounded-xl border border-border p-4">
        <div className="flex items-center justify-between gap-3">
          <h4 className="text-sm font-semibold text-content">Investigator conclusions</h4>
          <span className="text-xs text-content-muted">{investigator_reports.length} {investigator_reports.length === 1 ? 'report' : 'reports'}</span>
        </div>
        {investigator_reports.length > 0 ? (
          <div className="mt-3 grid gap-3">
            {investigator_reports.map((investigator) => (
              <section key={investigator.investigator} className="rounded-lg border border-border bg-surface-subtle/50 p-4">
                <h5 className="text-xs font-semibold uppercase tracking-wide text-primary">
                  {readableLabel(investigator.investigator)} investigator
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
            <h4 className="text-sm font-semibold text-content">Supporting data</h4>
            <p className="mt-1 text-xs leading-5 text-content-muted">Data used to support the investigator conclusions.</p>
          </div>
          <span className="font-mono text-[10px] text-content-muted">{report.experiment_id}</span>
        </div>
        <div className="mt-3 space-y-2">
          {report.views.length > 0
            ? report.views.map((view) => <EvidenceView key={view.evidence_ref} view={view} />)
            : <p className="text-sm text-content-muted">No supporting data was produced.</p>}
        </div>
      </section>

      {showCanonicalJson ? <JsonDisclosure title="Technical details: validation record" value={result} /> : null}
    </div>
  )
}

export function ValidationReportCard({ result }: { result: ValidationRunResult }) {
  return (
    <section className="space-y-4">
      <h3 className="text-sm font-semibold text-content">Validation report</h3>
      <ValidationReport result={result} />
    </section>
  )
}

function ValidationTestDetails({
  snapshot,
  performanceMetrics,
  riskMetrics,
}: {
  snapshot: MarketDataSnapshotMetadata | null
  performanceMetrics: ValidationPerformanceMetrics | null
  riskMetrics: ValidationRiskMetrics | null
}) {
  if (!snapshot && !performanceMetrics && !riskMetrics) return null

  return (
    <section className="space-y-4">
      {performanceMetrics || riskMetrics ? (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {performanceMetrics ? <Metric label="Benchmark return" value={formatPercent(performanceMetrics.benchmark_return_pct)} /> : null}
          {performanceMetrics ? <Metric label="CAGR" value={formatPercent(performanceMetrics.cagr_pct)} /> : null}
          {performanceMetrics ? <Metric label="Win rate" value={formatPercent(performanceMetrics.win_rate_pct)} /> : null}
          {performanceMetrics ? <Metric label="Profit factor" value={formatProfitFactor(performanceMetrics.profit_factor)} /> : null}
          {performanceMetrics ? <Metric label="Trades" value={performanceMetrics.number_of_trades} /> : null}
          {riskMetrics ? <Metric label="Volatility" value={formatPercent(riskMetrics.annualized_volatility_pct)} /> : null}
          {riskMetrics ? <Metric label="Sortino" value={formatNumber(riskMetrics.sortino_ratio)} /> : null}
          {riskMetrics ? <Metric label="Downside deviation" value={formatPercent(riskMetrics.downside_deviation_pct)} /> : null}
          {riskMetrics ? <Metric label="Worst day" value={formatPercent(riskMetrics.worst_day_return_pct)} /> : null}
        </dl>
      ) : null}
      {snapshot ? (
        <section className={performanceMetrics || riskMetrics ? 'border-t border-border pt-4' : ''}>
          <p className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Test setup</p>
          <dl className="mt-3 grid grid-cols-2 gap-2">
            <Metric label="Validation window" value={`${snapshot.request.test_start_date} → ${snapshot.request.test_end_date}`} />
            <Metric label="Provider" value={snapshot.provider} />
            <Metric label="Interval" value={snapshot.request.interval} />
            <Metric label="Warmup" value={`${snapshot.request.warmup_trading_days} trading days`} />
          </dl>
          <p className="mt-3 text-xs leading-5 text-content-secondary">{snapshot.request.date_selection_rationale}</p>
          {snapshot.coverage.length > 0 ? (
            <div className="mt-4">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Coverage</p>
              <div className="mt-2 grid gap-2">
                {snapshot.coverage.map((coverage) => (
                  <section key={coverage.symbol} className="rounded-lg border border-border bg-surface-subtle/50 p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-content">{coverage.symbol}</span>
                      <StatusPill tone={coverage.has_test_window_data ? 'success' : 'danger'}>
                        {coverage.has_test_window_data ? 'Available' : 'Missing'}
                      </StatusPill>
                    </div>
                    <p className="mt-2 text-xs text-content-secondary">{coverage.actual_start_date ?? '—'} → {coverage.actual_end_date ?? '—'} · {coverage.observation_count} observations</p>
                  </section>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      ) : null}
    </section>
  )
}

export function ValidationExperimentCard({
  result,
  progress,
}: {
  result?: ValidationRunResult
  progress?: ProgressiveValidationExperiment
}) {
  const experiment = result?.experiment ?? progress
  if (!experiment) return null

  const performanceMetrics = progress?.performance_metrics ?? null
  const riskMetrics = progress?.risk_metrics ?? null
  const chartViews = progress?.chart_views ?? result?.report.chart_views ?? []
  const chartModels = chartViews.flatMap((view) => {
    const model = buildEvidenceChartModel(view.data, view.view_type, view.evidence_ref)
    return model ? [{ reference: view.evidence_ref, model }] : []
  })
  const warnings = compactWarnings(progress?.warnings, experiment.data_snapshot?.warnings)

  return (
    <section className="space-y-4">
      {experiment.status !== 'completed' ? (
        <StatusPill tone="warning">{readableLabel(experiment.status)}</StatusPill>
      ) : null}
      {performanceMetrics || riskMetrics ? (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {performanceMetrics ? <Metric label="Total return" value={formatPercent(performanceMetrics.total_return_pct)} /> : null}
          {performanceMetrics ? <Metric label="Excess return" value={formatPercent(performanceMetrics.excess_return_pct)} /> : null}
          {performanceMetrics ? <Metric label="Sharpe ratio" value={formatNumber(performanceMetrics.sharpe_ratio)} /> : null}
          {riskMetrics ? <Metric label="Max drawdown" value={formatPercent(riskMetrics.max_drawdown_pct)} /> : null}
        </dl>
      ) : null}
      {chartModels.length > 0 ? (
        <section className="space-y-3" aria-label="Validation backtest charts">
          <h3 className="text-sm font-semibold text-content">Backtest charts</h3>
          {chartModels.map(({ reference, model }) => (
            <Suspense key={reference} fallback={<div className="h-56 animate-pulse rounded-lg bg-surface-subtle" />}>
              <LazyEvidenceChart model={model} />
            </Suspense>
          ))}
        </section>
      ) : null}
      {experiment.failure ? (
        <div className="rounded-lg border border-danger-border bg-danger-soft p-4 text-sm text-danger">
          <p className="font-semibold">{readableLabel(experiment.failure.stage)} · {readableLabel(experiment.failure.error_type)}</p>
          <p className="mt-1 leading-6">{experiment.failure.message}</p>
        </div>
      ) : null}
      <ValidationTestDetails
        snapshot={experiment.data_snapshot}
        performanceMetrics={performanceMetrics}
        riskMetrics={riskMetrics}
      />
      {warnings.length > 0 ? (
        <section className="border-t border-border pt-3">
          <p className="mb-2 text-xs font-semibold text-warning">Data warnings</p>
          <TextList items={warnings} tone="warning" />
        </section>
      ) : null}
    </section>
  )
}

export function ValidationInvestigatorCard({
  result,
  investigator,
  report,
  views,
  chartViews,
}: {
  result?: ValidationRunResult
  investigator?: string
  report?: InvestigatorReport
  views?: CompiledEvidenceView[]
  chartViews?: RuntimeChartView[]
}) {
  const investigatorReport = report ?? result?.investigator_reports.find(
    (item) => item.investigator === investigator,
  )
  const referencedViews = useMemo(() => views ?? result?.report.views ?? [], [result, views])
  const citedReferenceKey = investigatorReport?.conclusions
    .flatMap((conclusion) => conclusion.evidence_refs)
    .join('\u0000') ?? ''
  const chartModels = useMemo(() => {
    const core = chartViews ?? result?.report.chart_views ?? []
    const citedReferences = new Set(citedReferenceKey.split('\u0000').filter(Boolean))
    const chartable = new Map<string, { evidence_ref: string; view_type: string; data: unknown }>()
    for (const view of core) {
      if (view.evidence_ref.startsWith(`${investigatorReport?.investigator}.`)) chartable.set(view.evidence_ref, view)
    }
    for (const view of referencedViews) {
      if (citedReferences.has(view.evidence_ref)) chartable.set(view.evidence_ref, view)
    }
    return [...chartable.values()]
      .filter((view) => ['line_chart', 'area_chart', 'bar_chart'].includes(view.view_type))
      .flatMap((view) => {
        const model = buildEvidenceChartModel(view.data, view.view_type, view.evidence_ref)
        return model ? [{ reference: view.evidence_ref, model }] : []
      })
  }, [chartViews, citedReferenceKey, investigatorReport?.investigator, referencedViews, result])

  if (!investigatorReport) {
    return <p className="text-sm text-content-muted">No investigator report was produced.</p>
  }

  const showEvidence = Boolean(result || views)
  return (
    <section className="space-y-5">
      {chartModels.length > 0 ? (
        <section className="space-y-3" aria-label="Investigator charts">
          <h3 className="text-sm font-semibold text-content">Charts</h3>
          {chartModels.map(({ reference, model }) => (
            <Suspense key={reference} fallback={<div className="h-56 animate-pulse rounded-lg bg-surface-subtle" />}>
              <LazyEvidenceChart model={model} />
            </Suspense>
          ))}
        </section>
      ) : null}
      <h3 className="text-sm font-semibold text-content">Key findings</h3>
      {investigatorReport.conclusions.length > 0 ? (
        <ClaimEvidenceList
          claims={investigatorReport.conclusions.map((conclusion) => ({
            id: conclusion.conclusion_id,
            text: conclusion.text,
            evidence: showEvidence ? evidenceItemsFromViews(referencedViews, conclusion.evidence_refs) : [],
          }))}
          showEvidence={showEvidence}
        />
      ) : <p className="text-sm text-content-muted">This investigator returned no conclusions.</p>}
    </section>
  )
}

export function ValidationVerdictCard({
  result,
  verdict: suppliedVerdict,
}: {
  result?: ValidationRunResult
  verdict?: ValidationVerdict
}) {
  const verdict = suppliedVerdict ?? result?.verdict
  if (!verdict) return null

  return (
    <section className="space-y-4">
      <StatusPill tone={verdictTone(verdict.outcome)}>{readableLabel(verdict.outcome)}</StatusPill>
      <p className="whitespace-pre-wrap text-sm leading-6 text-content-secondary">{verdict.reasoning}</p>
      {result ? <ClaimEvidenceDisclosure evidence={evidenceItems(result, verdict.evidence_refs)} /> : null}
    </section>
  )
}
