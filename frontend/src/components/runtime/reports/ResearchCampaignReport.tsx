import type {
  DiscoveryRunSummary,
  FinalistValidationResult,
  ResearchCampaignResult,
  StrategyFamilySpec,
  ValidationCandidate,
} from '@/api/runtimeTypes'
import { Card } from '@/components/ui'
import { DisclosureSummary } from '../DisclosureSummary'
import {
  BacktestMetricsGrid,
  CodeDisclosure,
  JsonDisclosure,
  Metric,
  ParameterTable,
  ReferenceList,
  ReportSection,
  StatusPill,
  TextList,
} from './ReportPrimitives'
import { formatNumber, formatPercent, humanize } from './reportFormatters'

const SECTION_PREFIX = 'campaign-report'

function sectionId(name: string): string {
  return `${SECTION_PREFIX}-${name}`
}

function outcomeTone(
  outcome: ResearchCampaignResult['outcome'],
): 'success' | 'warning' | 'danger' {
  if (outcome === 'COMPLETED') return 'success'
  if (outcome === 'DISCOVERY_INSUFFICIENT_EVIDENCE') return 'danger'
  return 'warning'
}

function verdictTone(outcome: string): 'success' | 'warning' | 'danger' {
  if (outcome === 'SUPPORTED') return 'success'
  if (outcome === 'NOT_SUPPORTED') return 'danger'
  return 'warning'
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
}: {
  validation: FinalistValidationResult
  finalist?: ValidationCandidate
}) {
  const verdict = validation.result.verdict
  const hypothesis = finalist?.hypothesis

  return (
    <article className="overflow-hidden rounded-xl border border-border bg-surface shadow-card">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border bg-surface-subtle/50 px-5 py-4">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-[0.13em] text-primary">Independent validation decision</p>
          <h4 className="mt-1 text-base font-semibold leading-6 text-content">
            {hypothesis?.thesis ?? validation.hypothesis_id}
          </h4>
          {hypothesis ? (
            <p className="mt-1 break-all font-mono text-[10px] text-content-muted">{hypothesis.hypothesis_id}</p>
          ) : null}
        </div>
        <StatusPill tone={verdictTone(verdict.outcome)}>{humanize(verdict.outcome)}</StatusPill>
      </header>
      <div className="space-y-5 p-5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-content-muted">Conclusion</p>
          <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-content-secondary">{verdict.reasoning}</p>
        </div>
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
        <p className="border-t border-border pt-3 text-xs text-content-muted">
          Based on {verdict.conclusion_refs.length} investigator conclusions and {verdict.evidence_refs.length} cited evidence views.
        </p>
      </div>
    </article>
  )
}

function ResearchBasis({ campaign }: { campaign: ResearchCampaignResult }) {
  if (campaign.theses.length === 0) {
    return <p className="text-sm text-content-muted">No thesis passed the research evidence boundary.</p>
  }

  return (
    <div className="grid gap-4">
      {campaign.theses.map((thesis) => (
        <article key={thesis.thesis_id} className="rounded-xl border border-border bg-surface p-5">
          <span className="font-mono text-[10px] font-semibold text-primary">{thesis.thesis_id}</span>
          <h4 className="mt-1 text-base font-semibold leading-6 text-content">{thesis.claim}</h4>
          <p className="mt-3 text-sm leading-6 text-content-secondary">
            <span className="font-semibold text-content">Mechanism: </span>{thesis.mechanism}
          </p>
          <p className="mt-2 text-sm leading-6 text-content-secondary">{thesis.rationale}</p>
          <details className="group mt-4 overflow-hidden rounded-lg border border-border bg-canvas">
            <DisclosureSummary className="px-4 py-3">
              <span className="text-xs font-semibold text-content-secondary">Supporting data and review criteria</span>
            </DisclosureSummary>
            <div className="space-y-4 border-t border-border p-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-success">Supporting evidence</p>
                  <ReferenceList items={thesis.supporting_evidence} />
                </div>
                <div>
                  <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-warning">Conflicting evidence</p>
                  <ReferenceList items={thesis.conflicting_evidence} />
                </div>
              </div>
              <div className="border-t border-border pt-4">
                <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-content-muted">Falsification criteria</p>
                <TextList items={thesis.falsification_criteria} />
              </div>
            </div>
          </details>
        </article>
      ))}
    </div>
  )
}

function BacktestRun({ title, run }: { title: string; run: DiscoveryRunSummary }) {
  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h5 className="text-xs font-semibold uppercase tracking-wide text-content-secondary">{title}</h5>
        <span className="font-mono text-[10px] text-content-muted">{run.run_id}</span>
      </div>
      <div className="mt-3"><BacktestMetricsGrid metrics={run.metrics} /></div>
      {run.warnings.length > 0 ? (
        <div className="mt-3 rounded-lg border border-warning-border bg-warning-soft p-3">
          <TextList items={run.warnings} tone="warning" />
        </div>
      ) : null}
    </section>
  )
}

function StrategyFamily({ family }: { family: StrategyFamilySpec }) {
  return (
    <details className="group overflow-hidden rounded-xl border border-border bg-surface">
      <DisclosureSummary className="px-4 py-4">
        <span className="min-w-0">
          <span className="block break-all font-mono text-xs font-semibold text-primary">{family.family_id}</span>
          <span className="mt-1 block text-sm text-content-secondary">{family.rationale}</span>
        </span>
      </DisclosureSummary>
      <div className="space-y-4 border-t border-border p-4">
        <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          <Metric label="Thesis" value={family.thesis_id} mono />
          <Metric label="Universe" value={family.universe.join(', ')} />
          <Metric label="Benchmark" value={family.benchmark} />
          <Metric label="Holding period" value={family.holding_period ?? 'Not specified'} />
          <Metric label="Warmup" value={`${family.warmup_trading_days} trading days`} />
          <Metric label="Max positions" value={family.max_positions} />
          <Metric label="Family hash" value={family.family_hash ?? 'Not frozen'} mono />
        </dl>
        <div className="grid gap-3 lg:grid-cols-3">
          {family.parameter_sets.map((parameterSet) => (
            <section key={parameterSet.parameter_set_id} className="rounded-lg border border-border bg-surface-subtle/40 p-3">
              <h5 className="text-xs font-semibold uppercase tracking-wide text-primary">{parameterSet.parameter_set_id}</h5>
              <p className="mt-2 text-xs leading-5 text-content-secondary">{parameterSet.rationale}</p>
              <div className="mt-3"><ParameterTable parameters={parameterSet.parameters} /></div>
            </section>
          ))}
        </div>
        <CodeDisclosure
          title="Signal rules and strategy source"
          code={family.strategy_code}
          metadata={(
            <dl className="grid gap-3 text-xs sm:grid-cols-2">
              <div><dt className="font-semibold text-content-muted">Signal</dt><dd className="mt-1 text-content-secondary">{family.signal_description}</dd></div>
              <div><dt className="font-semibold text-content-muted">Entry</dt><dd className="mt-1 text-content-secondary">{family.entry_rule}</dd></div>
              <div><dt className="font-semibold text-content-muted">Exit</dt><dd className="mt-1 text-content-secondary">{family.exit_rule}</dd></div>
            </dl>
          )}
        />
      </div>
    </details>
  )
}

function Finalist({ finalist }: { finalist: ValidationCandidate }) {
  const { hypothesis, discovery_lineage: lineage } = finalist
  return (
    <details className="group overflow-hidden rounded-xl border border-border bg-surface">
      <DisclosureSummary className="px-4 py-4">
        <span className="min-w-0">
          <span className="block break-all font-mono text-xs font-semibold text-primary">{hypothesis.hypothesis_id}</span>
          <span className="mt-1 block text-sm text-content-secondary">{hypothesis.thesis}</span>
        </span>
      </DisclosureSummary>
      <div className="space-y-4 border-t border-border p-4">
        <p className="text-sm leading-6 text-content-secondary">{hypothesis.rationale}</p>
        <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          <Metric label="Universe" value={hypothesis.universe.join(', ')} />
          <Metric label="Benchmark" value={hypothesis.benchmark} />
          <Metric label="Holding period" value={hypothesis.holding_period ?? 'Not specified'} />
          <Metric label="Selected candidate" value={lineage.selected_candidate_id} mono />
          <Metric label="Family" value={lineage.family_id} mono />
          <Metric label="Test specification" value={lineage.discovery_spec_hash} mono />
        </dl>
        <ParameterTable parameters={hypothesis.parameters} />
        <CodeDisclosure title="Frozen hypothesis source" code={hypothesis.strategy_code} />
        {finalist.parameter_variants.length > 0 ? (
          <JsonDisclosure title="Preregistered sensitivity variants" value={finalist.parameter_variants} />
        ) : null}
      </div>
    </details>
  )
}

function DiscoveryAppendix({ campaign }: { campaign: ResearchCampaignResult }) {
  const discovery = campaign.discovery
  if (!discovery) return <p className="text-sm text-content-muted">Historical testing was not reached.</p>

  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Metric label="Status" value={discovery.failure ? 'Failed' : 'Completed'} />
        <Metric label="Candidates" value={discovery.candidates.length} />
        <Metric label="Data provider" value={discovery.snapshot?.provider ?? 'Unavailable'} />
      </dl>
      {discovery.failure ? (
        <p className="rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger">
          {humanize(discovery.failure.stage)} · {discovery.failure.error_type}: {discovery.failure.message}
        </p>
      ) : null}
      {discovery.snapshot ? <JsonDisclosure title="Technical details: historical-test data" value={discovery.snapshot} /> : null}
      <JsonDisclosure title="Technical details: historical-test specification" value={discovery.specification} />
      <div className="space-y-3">
        {discovery.candidates.map((candidate) => (
          <details key={candidate.candidate_id} className="group overflow-hidden rounded-xl border border-border bg-surface">
            <DisclosureSummary
              className="px-4 py-4"
              trailing={<StatusPill tone={candidate.status === 'COMPLETED' ? 'success' : 'danger'}>{candidate.status}</StatusPill>}
            >
              <span className="font-mono text-xs font-semibold text-primary">{candidate.candidate_id}</span>
            </DisclosureSummary>
            <div className="space-y-3 border-t border-border p-4">
              {candidate.baseline ? <BacktestRun title="Baseline" run={candidate.baseline} /> : null}
              {candidate.cost_stress ? <BacktestRun title="Transaction-cost stress" run={candidate.cost_stress} /> : null}
              {candidate.delay_stress ? <BacktestRun title="Execution-delay stress" run={candidate.delay_stress} /> : null}
              {candidate.subperiods.length > 0 ? (
                <JsonDisclosure title={`Subperiod runs (${candidate.subperiods.length})`} value={candidate.subperiods} />
              ) : null}
              {candidate.eligibility_failures.length > 0 ? (
                <div className="rounded-lg border border-warning-border bg-warning-soft p-3">
                  <TextList items={candidate.eligibility_failures} tone="warning" />
                </div>
              ) : null}
            </div>
          </details>
        ))}
      </div>
      {discovery.diagnostics.length > 0 ? (
        <JsonDisclosure title="Technical details: selection diagnostics" value={discovery.diagnostics} />
      ) : null}
    </div>
  )
}

function TechnicalAppendix({ campaign }: { campaign: ResearchCampaignResult }) {
  return (
    <Card id={sectionId('appendix')} className="scroll-mt-20 overflow-hidden">
      <details className="group/outer">
        <DisclosureSummary
          className="px-5 py-4"
          trailing={<StatusPill>Optional</StatusPill>}
          chevronScope="outer"
        >
          <span>
            <span className="block text-base font-semibold text-content">Technical appendix</span>
            <span className="mt-1 block text-xs leading-5 text-content-muted">
              Methodology, strategy source, test diagnostics, lineage, and technical details.
            </span>
          </span>
        </DisclosureSummary>
        <div className="space-y-6 border-t border-border p-5">
          <section>
            <h4 className="text-sm font-semibold text-content">Campaign scope</h4>
            <dl className="mt-3 grid grid-cols-2 gap-2 lg:grid-cols-4">
              <Metric label="Campaign ID" value={campaign.campaign_id} mono />
              <Metric label="Research cutoff" value={campaign.windows.research_cutoff_date} />
              <Metric label="Discovery window" value={`${campaign.windows.discovery_start_date} → ${campaign.windows.discovery_end_date}`} />
              <Metric label="Validation window" value={`${campaign.windows.validation_start_date} → ${campaign.windows.validation_end_date}`} />
            </dl>
          </section>

          {campaign.strategy_families.length > 0 ? (
            <section className="border-t border-border pt-5">
              <h4 className="text-sm font-semibold text-content">Strategy definitions</h4>
              <div className="mt-3 space-y-3">
                {campaign.strategy_families.map((family) => <StrategyFamily key={family.family_id} family={family} />)}
              </div>
            </section>
          ) : null}

          <section className="border-t border-border pt-5">
              <h4 className="text-sm font-semibold text-content">Historical testing</h4>
            <div className="mt-3"><DiscoveryAppendix campaign={campaign} /></div>
          </section>

          {campaign.selection ? (
            <section className="border-t border-border pt-5">
              <h4 className="text-sm font-semibold text-content">Selection rationale</h4>
              <div className="mt-3 space-y-3">
                {campaign.selection.selections.map((selection) => (
                  <article key={selection.candidate_id} className="rounded-xl border border-border p-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-primary">{selection.candidate_id}</span>
                      <StatusPill>{selection.family_id}</StatusPill>
                    </div>
                    {selection.reasons.map((reason, index) => (
                      <div key={`${selection.candidate_id}-${index}`} className="mt-3">
                        <p className="text-sm leading-6 text-content-secondary">{reason.text}</p>
                        <div className="mt-2"><ReferenceList items={reason.evidence_refs} /></div>
                      </div>
                    ))}
                  </article>
                ))}
              </div>
            </section>
          ) : null}

          {campaign.finalists.length > 0 ? (
            <section className="border-t border-border pt-5">
              <h4 className="text-sm font-semibold text-content">Frozen finalist specifications</h4>
              <div className="mt-3 space-y-3">
                {campaign.finalists.map((finalist) => <Finalist key={finalist.hypothesis.hypothesis_id} finalist={finalist} />)}
              </div>
            </section>
          ) : null}

          <section className="border-t border-border pt-5">
            <p className="mb-3 text-xs leading-5 text-content-muted">
              Select individual Validation nodes in the workflow for investigator-specific conclusions and cited evidence.
            </p>
            <JsonDisclosure title="Technical details: research campaign" value={campaign} />
          </section>
        </div>
      </details>
    </Card>
  )
}

export function ResearchCampaignReport({ campaign }: { campaign: ResearchCampaignResult }) {
  const decisionLimitations = unique([
    ...campaign.limitations,
    ...campaign.validations.flatMap((validation) => validation.result.verdict.limitations),
  ])
  const technicalWarnings = unique([
    ...campaign.strategy_families.flatMap((family) => family.limitations),
    ...(campaign.discovery?.snapshot?.warnings ?? []),
    ...(campaign.discovery?.candidates.flatMap((candidate) => candidate.warnings) ?? []),
  ]).filter((warning) => !decisionLimitations.includes(warning))
  const hasLimitations = decisionLimitations.length > 0 || technicalWarnings.length > 0
  const navigation = [
    ['summary', 'Decision'],
    ...(campaign.theses.length > 0 ? [['basis', 'Research basis']] : []),
    ...(hasLimitations ? [['limitations', 'Limitations']] : []),
    ['appendix', 'Technical appendix'],
  ]

  return (
    <div className="space-y-5">
      <nav
        aria-label="Final report sections"
        className="sticky top-0 z-20 -mx-1 overflow-x-auto rounded-xl border border-border bg-surface/95 p-2 shadow-card backdrop-blur"
      >
        <div className="flex min-w-max gap-1">
          {navigation.map(([id, label]) => (
            <a
              key={id}
              href={`#${sectionId(id)}`}
              className="rounded-lg px-3 py-2 text-xs font-semibold text-content-muted transition hover:bg-primary-soft hover:text-primary"
            >
              {label}
            </a>
          ))}
        </div>
      </nav>

      <ReportSection
        id={sectionId('summary')}
        title="Final research report"
        description="Decision-focused synthesis of the research campaign and independent validation results."
        trailing={<StatusPill tone={outcomeTone(campaign.outcome)}>{humanize(campaign.outcome)}</StatusPill>}
      >
        <div className="space-y-5">
          <dl className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <Metric label="Research theses" value={campaign.theses.length} />
            <Metric label="Tested finalists" value={campaign.finalists.length} />
            <Metric label="Validation decisions" value={campaign.validations.length} />
          </dl>
          {campaign.validations.length > 0 ? (
            <div className="space-y-4">
              {campaign.validations.map((validation) => (
                <DecisionCard
                  key={validation.hypothesis_id}
                  validation={validation}
                  finalist={campaign.finalists.find(
                    (item) => item.hypothesis.hypothesis_id === validation.hypothesis_id,
                  )}
                />
              ))}
            </div>
          ) : (
            <div className="rounded-xl border border-warning-border bg-warning-soft p-4">
              <p className="text-sm font-semibold text-warning">No independent validation decision was produced.</p>
              <p className="mt-1 text-sm leading-6 text-content-secondary">
                The campaign ended at {humanize(campaign.outcome).toLowerCase()}. Review the research basis and limitations below.
              </p>
            </div>
          )}
        </div>
      </ReportSection>

      {campaign.theses.length > 0 ? (
        <ReportSection
          id={sectionId('basis')}
          title="Research basis"
          description="The central supported claims behind the tested strategies."
        >
          <ResearchBasis campaign={campaign} />
        </ReportSection>
      ) : null}

      {hasLimitations ? (
        <ReportSection
          id={sectionId('limitations')}
          title="Limitations and decision risks"
          description="Material qualifications that should travel with the final conclusion."
          trailing={<StatusPill tone="warning">{decisionLimitations.length + technicalWarnings.length} reported</StatusPill>}
        >
          <TextList items={decisionLimitations.length > 0 ? decisionLimitations : technicalWarnings} tone="warning" />
          {decisionLimitations.length > 0 && technicalWarnings.length > 0 ? (
            <details className="group mt-4 overflow-hidden rounded-lg border border-border bg-canvas">
              <DisclosureSummary className="px-4 py-3">
                <span className="text-xs font-semibold text-content-secondary">
                  Additional data and execution warnings ({technicalWarnings.length})
                </span>
              </DisclosureSummary>
              <div className="border-t border-border p-4">
                <TextList items={technicalWarnings} tone="warning" />
              </div>
            </details>
          ) : null}
        </ReportSection>
      ) : null}

      <TechnicalAppendix campaign={campaign} />
    </div>
  )
}
