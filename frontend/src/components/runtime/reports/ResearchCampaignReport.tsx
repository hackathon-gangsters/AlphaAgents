import type {
  FinalistValidationResult,
  ResearchCampaignResult,
  ValidationCandidate,
} from '@/api/runtimeTypes'
import { Metric, StatusPill, TextList } from './ReportPrimitives'
import { formatNumber, formatPercent } from './reportFormatters'

function verdictTone(outcome: string): 'success' | 'warning' | 'danger' {
  if (outcome === 'SUPPORTED') return 'success'
  if (outcome === 'NOT_SUPPORTED') return 'danger'
  return 'warning'
}

function verdictLabel(outcome: string): string {
  const label = outcome.replaceAll('_', ' ').toLowerCase()
  return `${label.slice(0, 1).toUpperCase()}${label.slice(1)}`
}

function unique(items: string[]): string[] {
  return [...new Set(items.map((item) => item.trim()).filter(Boolean))]
}

function evidenceMetric(
  validation: FinalistValidationResult,
  evidenceRef: string,
  format: 'number' | 'percent',
): string {
  const value = validation.result.report.views.find(
    (view) => view.evidence_ref === evidenceRef,
  )?.data
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'Not reported'
  return format === 'percent' ? formatPercent(value) : formatNumber(value)
}

function DecisionCard({
  validation,
  finalist,
  validationWindow,
}: {
  validation: FinalistValidationResult
  finalist?: ValidationCandidate
  validationWindow: string
}) {
  const verdict = validation.result.verdict
  const hypothesis = finalist?.hypothesis

  return (
    <article className="overflow-hidden rounded-xl border border-border bg-surface shadow-card">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border bg-surface-subtle/50 px-5 py-4">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-[0.13em] text-primary">Independent validation</p>
          <h3 className="mt-1 text-base font-semibold leading-6 text-content">
            {hypothesis?.thesis ?? 'Validated strategy'}
          </h3>
        </div>
        <StatusPill tone={verdictTone(verdict.outcome)}>{verdictLabel(verdict.outcome)}</StatusPill>
      </header>
      <div className="space-y-5 p-5">
        {hypothesis ? (
          <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            <Metric label="Universe" value={hypothesis.universe.join(', ')} />
            <Metric label="Benchmark" value={hypothesis.benchmark} />
            <Metric label="Holding period" value={hypothesis.holding_period ?? 'Not specified'} />
            <Metric label="Validation window" value={validationWindow} />
          </dl>
        ) : null}

        <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          <Metric
            label="Total return"
            value={evidenceMetric(validation, 'performance.metrics.total_return_pct', 'percent')}
          />
          <Metric
            label="Sharpe ratio"
            value={evidenceMetric(validation, 'performance.metrics.sharpe_ratio', 'number')}
          />
          <Metric
            label="Max drawdown"
            value={evidenceMetric(validation, 'risk.metrics.max_drawdown_pct', 'percent')}
          />
          <Metric
            label="Annual volatility"
            value={evidenceMetric(validation, 'risk.metrics.annualized_volatility_pct', 'percent')}
          />
        </dl>

        <div className="border-t border-border pt-4">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">Why</p>
          <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-content-secondary">{verdict.reasoning}</p>
        </div>
      </div>
    </article>
  )
}

function outcomeDetails(outcome: ResearchCampaignResult['outcome']): {
  label: string
  tone: 'warning' | 'danger' | 'neutral'
  message: string
} {
  switch (outcome) {
    case 'INSUFFICIENT_RESEARCH_EVIDENCE':
      return {
        label: 'Insufficient research evidence',
        tone: 'warning',
        message: 'The campaign stopped before an independent validation decision could be made.',
      }
    case 'DISCOVERY_INSUFFICIENT_EVIDENCE':
      return {
        label: 'Insufficient historical evidence',
        tone: 'danger',
        message: 'Historical testing did not produce an eligible strategy for independent validation.',
      }
    case 'NO_ELIGIBLE_FINALISTS':
      return {
        label: 'No eligible finalists',
        tone: 'warning',
        message: 'No strategy met the discovery criteria required for independent validation.',
      }
    default:
      return {
        label: 'No validation decision produced',
        tone: 'neutral',
        message: 'The campaign completed without an independent validation decision.',
      }
  }
}

function NoDecisionPanel({ campaign }: { campaign: ResearchCampaignResult }) {
  const outcome = outcomeDetails(campaign.outcome)

  return (
    <section className="rounded-xl border border-border bg-surface p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-content">{outcome.label}</h3>
          <p className="mt-2 text-sm leading-6 text-content-secondary">{outcome.message}</p>
        </div>
        <StatusPill tone={outcome.tone}>{outcome.label}</StatusPill>
      </div>
    </section>
  )
}

export function ResearchCampaignReport({ campaign }: { campaign: ResearchCampaignResult }) {
  const decisionRisks = unique([
    ...campaign.limitations,
    ...campaign.validations.flatMap((validation) => validation.result.verdict.limitations),
  ])
  const validationWindow = `${campaign.windows.validation_start_date} → ${campaign.windows.validation_end_date}`

  return (
    <div className="space-y-5">
      {campaign.validations.length > 0 ? (
        <section className="space-y-4" aria-label="Independent validation decisions">
          {campaign.validations.map((validation) => (
            <DecisionCard
              key={validation.hypothesis_id}
              validation={validation}
              finalist={campaign.finalists.find(
                (item) => item.hypothesis.hypothesis_id === validation.hypothesis_id,
              )}
              validationWindow={validationWindow}
            />
          ))}
        </section>
      ) : (
        <NoDecisionPanel campaign={campaign} />
      )}

      {decisionRisks.length > 0 ? (
        <section className="border-t border-border pt-5">
          <h3 className="text-sm font-semibold text-content">Decision risks</h3>
          <p className="mt-1 text-xs leading-5 text-content-muted">
            Material qualifications attached to this campaign and its validation verdicts.
          </p>
          <div className="mt-3">
            <TextList items={decisionRisks} tone="warning" />
          </div>
        </section>
      ) : null}
    </div>
  )
}
