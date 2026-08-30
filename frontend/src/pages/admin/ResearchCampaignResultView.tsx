import type {
  BacktestMetrics,
  ResearchCampaignResult,
  ScalarParameter,
  StrategyFamilySpec,
} from '@/api/runtimeTypes'
import { formatJson } from '@/pages/admin/formatJson'
import { ValidationResultView } from '@/pages/admin/ValidationResultView'

const OUTCOME_STYLE: Record<ResearchCampaignResult['outcome'], string> = {
  COMPLETED: 'border-emerald-700 bg-emerald-950/40 text-emerald-200',
  INSUFFICIENT_RESEARCH_EVIDENCE: 'border-amber-700 bg-amber-950/40 text-amber-200',
  NO_EXECUTABLE_STRATEGIES: 'border-amber-700 bg-amber-950/40 text-amber-200',
  DISCOVERY_INSUFFICIENT_EVIDENCE: 'border-rose-800 bg-rose-950/40 text-rose-200',
  NO_ELIGIBLE_STRATEGIES: 'border-amber-700 bg-amber-950/40 text-amber-200',
}

const VERDICT_ORDER = ['SUPPORTED', 'MIXED', 'NOT_SUPPORTED', 'INSUFFICIENT_EVIDENCE'] as const

function Metric({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="text-xs text-zinc-500">{label}</dt>
      <dd className={`mt-1 break-all text-zinc-200 ${mono ? 'font-mono text-xs' : ''}`}>{value}</dd>
    </div>
  )
}

function ParameterTable({ parameters }: { parameters: Record<string, ScalarParameter> }) {
  return (
    <table className="w-full text-left text-xs">
      <thead className="border-b border-zinc-800 text-zinc-500">
        <tr>
          <th className="px-2 py-2">Parameter</th>
          <th className="px-2 py-2">Value</th>
          <th className="px-2 py-2">Description</th>
        </tr>
      </thead>
      <tbody>
        {Object.entries(parameters).map(([name, parameter]) => (
          <tr key={name} className="border-b border-zinc-900 text-zinc-300">
            <td className="px-2 py-2 font-mono">{name}</td>
            <td className="px-2 py-2 font-mono">{String(parameter.value)}{parameter.unit ? ` ${parameter.unit}` : ''}</td>
            <td className="px-2 py-2">{parameter.description}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function List({ items, empty = 'None.' }: { items: string[]; empty?: string }) {
  if (items.length === 0) return <p className="mt-2 text-sm text-zinc-500">{empty}</p>
  return (
    <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-zinc-300">
      {items.map((item) => <li key={item}>{item}</li>)}
    </ul>
  )
}

function StrategyFamilyCard({ family }: { family: StrategyFamilySpec }) {
  return (
    <article className="rounded border border-zinc-800 bg-zinc-950/60 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-medium text-indigo-200">{family.family_id}</h3>
          <p className="mt-1 text-sm text-zinc-300">{family.rationale}</p>
        </div>
        <span className="font-mono text-xs text-zinc-500">thesis {family.thesis_id}</span>
      </div>
      <dl className="mt-4 grid gap-3 text-sm md:grid-cols-2 lg:grid-cols-4">
        <Metric label="Universe" value={family.universe.join(', ')} />
        <Metric label="Benchmark" value={family.benchmark} />
        <Metric label="Warmup" value={`${family.warmup_trading_days} trading days`} />
        <Metric label="Max positions" value={String(family.max_positions)} />
      </dl>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        {[family.baseline, ...family.sensitivity_variants].map((parameterSet) => (
          <section key={parameterSet.parameter_set_id} className="rounded border border-zinc-800 p-3">
            <h4 className="font-mono text-xs uppercase text-zinc-400">{parameterSet.parameter_set_id}</h4>
            <p className="mt-2 text-sm text-zinc-300">{parameterSet.rationale}</p>
            <div className="mt-3 overflow-x-auto"><ParameterTable parameters={parameterSet.parameters} /></div>
          </section>
        ))}
      </div>
      <details className="mt-4 rounded border border-zinc-800 p-3">
        <summary className="cursor-pointer text-sm text-zinc-300">Strategy source and rules</summary>
        <dl className="mt-3 grid gap-3 text-sm md:grid-cols-2">
          <Metric label="Signal" value={family.signal_description} />
          <Metric label="Holding period" value={family.holding_period ?? 'Not specified'} />
          <Metric label="Entry" value={family.entry_rule} />
          <Metric label="Exit" value={family.exit_rule} />
          <Metric label="Family hash" value={family.family_hash ?? 'Not frozen'} mono />
        </dl>
        <pre className="mt-4 max-h-80 overflow-auto whitespace-pre-wrap rounded bg-black/40 p-3 text-xs text-zinc-300">{family.strategy_code}</pre>
      </details>
      {family.limitations.length > 0 && (
        <div className="mt-4">
          <h4 className="text-sm text-amber-200">Limitations</h4>
          <List items={family.limitations} />
        </div>
      )}
    </article>
  )
}

function pct(value: number): string {
  return `${value.toFixed(2)}%`
}

function MetricValue({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-zinc-500">{label}</dt>
      <dd className="mt-1 text-sm text-zinc-200">{value}</dd>
    </div>
  )
}

function CandidateMetrics({ metrics }: { metrics: BacktestMetrics }) {
  return (
    <dl className="grid grid-cols-2 gap-2 text-xs lg:grid-cols-4">
      <MetricValue label="Return" value={pct(metrics.total_return_pct)} />
      <MetricValue label="Sharpe" value={metrics.sharpe_ratio.toFixed(2)} />
      <MetricValue label="Max drawdown" value={pct(metrics.max_drawdown_pct)} />
      <MetricValue label="Trades" value={String(metrics.num_trades)} />
    </dl>
  )
}

function DiscoveryView({ result }: { result: ResearchCampaignResult }) {
  const discovery = result.discovery
  if (discovery === null) return null

  return (
    <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-medium text-zinc-100">Discovery</h2>
          <p className="mt-1 text-sm text-zinc-400">Frozen candidate configurations tested on the older discovery window.</p>
        </div>
        <span className="font-mono text-xs text-zinc-500">{discovery.specification.spec_hash ?? 'No spec hash'}</span>
      </div>
      {discovery.snapshot && (
        <dl className="mt-4 grid gap-3 text-sm md:grid-cols-3">
          <Metric label="Window" value={`${discovery.snapshot.request.test_start_date} to ${discovery.snapshot.request.test_end_date}`} />
          <Metric label="Provider" value={`${discovery.snapshot.provider} ${discovery.snapshot.provider_library_version}`} />
          <Metric label="Data hash" value={discovery.snapshot.data_hash} mono />
        </dl>
      )}
      {discovery.failure && (
        <p className="mt-4 rounded border border-rose-900 bg-rose-950/40 p-3 text-sm text-rose-200">
          {discovery.failure.stage}: {discovery.failure.message}
        </p>
      )}
      {discovery.candidates.length > 0 && (
        <div className="mt-4 space-y-3">
          {discovery.candidates.map((candidate) => (
            <article key={candidate.candidate_id} className="rounded border border-zinc-800 bg-zinc-950/60 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-mono text-sm text-indigo-200">{candidate.candidate_id}</h3>
                <span className={`rounded px-2 py-0.5 text-xs ${candidate.status === 'COMPLETED' ? 'bg-emerald-900/60 text-emerald-200' : 'bg-rose-900/60 text-rose-200'}`}>{candidate.status}</span>
              </div>
              {candidate.baseline && <div className="mt-3"><CandidateMetrics metrics={candidate.baseline.metrics} /></div>}
              <div className="mt-3 grid gap-3 md:grid-cols-2">
                {candidate.cost_stress && <div><p className="text-xs text-zinc-500">Cost stress</p><CandidateMetrics metrics={candidate.cost_stress.metrics} /></div>}
                {candidate.delay_stress && <div><p className="text-xs text-zinc-500">Delay stress</p><CandidateMetrics metrics={candidate.delay_stress.metrics} /></div>}
              </div>
              {candidate.eligibility_failures.length > 0 && <div className="mt-3"><p className="text-xs text-amber-200">Eligibility failures</p><List items={candidate.eligibility_failures} /></div>}
              {candidate.warnings.length > 0 && <div className="mt-3"><p className="text-xs text-amber-200">Warnings</p><List items={candidate.warnings} /></div>}
              {candidate.failure && <p className="mt-3 text-sm text-rose-200">{candidate.failure.stage}: {candidate.failure.message}</p>}
            </article>
          ))}
        </div>
      )}
      {discovery.diagnostics.length > 0 && (
        <div className="mt-5 overflow-x-auto">
          <h3 className="mb-2 text-sm font-medium text-zinc-200">Selection diagnostics</h3>
          <table className="w-full text-left text-xs">
            <thead className="border-b border-zinc-800 text-zinc-500">
              <tr>
                <th className="px-2 py-2">Candidate</th>
                <th className="px-2 py-2">Eligible</th>
                <th className="px-2 py-2">Positive periods</th>
                <th className="px-2 py-2">Worst Sharpe</th>
                <th className="px-2 py-2">Cost return</th>
                <th className="px-2 py-2">Max drawdown</th>
                <th className="px-2 py-2">Trades</th>
              </tr>
            </thead>
            <tbody>
              {discovery.diagnostics.map((diagnostic) => (
                <tr key={diagnostic.candidate_id} className="border-b border-zinc-900 text-zinc-300">
                  <td className="px-2 py-2 font-mono">{diagnostic.candidate_id}</td>
                  <td className="px-2 py-2">{diagnostic.eligible ? 'yes' : 'no'}</td>
                  <td className="px-2 py-2">{diagnostic.positive_subperiod_count}/4</td>
                  <td className="px-2 py-2">{diagnostic.worst_subperiod_sharpe_ratio.toFixed(2)}</td>
                  <td className="px-2 py-2">{pct(diagnostic.cost_stress_total_return_pct)}</td>
                  <td className="px-2 py-2">{pct(diagnostic.maximum_drawdown_pct)}</td>
                  <td className="px-2 py-2">{diagnostic.baseline_trade_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export function ResearchCampaignResultView({ result }: { result: ResearchCampaignResult }) {
  const validations = result.candidate_validations
  const theses = result.thesis_records.flatMap((record) => record.thesis ? [record.thesis] : [])
  const strategyFamilies = result.strategy_records.flatMap((record) => record.family_records.flatMap((familyRecord) => familyRecord.family ? [familyRecord.family] : []))
  const verdictCounts = validations.reduce<Record<string, number>>((counts, validation) => {
    const outcome = validation.result.verdict.outcome
    counts[outcome] = (counts[outcome] ?? 0) + 1
    return counts
  }, {})

  return (
    <div className="mt-3 space-y-5">
      <section className={`rounded border p-4 ${OUTCOME_STYLE[result.outcome]}`}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-sm">Research campaign outcome</p>
            <p className="mt-1 text-xl font-semibold">{result.outcome.replaceAll('_', ' ')}</p>
          </div>
        </div>
        <dl className="mt-4 grid gap-3 text-sm md:grid-cols-2 lg:grid-cols-3">
          <Metric label="Campaign" value={result.campaign_id} mono />
          <Metric label="Research cutoff" value={result.windows.research_cutoff_date} />
          <Metric label="Discovery" value={`${result.windows.discovery_start_date} to ${result.windows.discovery_end_date}`} />
          <Metric label="Validation" value={`${result.windows.validation_start_date} to ${result.windows.validation_end_date}`} />
          <Metric label="Policy" value={result.policy.version} />
          <Metric label="Adaptive limits" value={`up to ${result.policy.max_theses} theses · ${result.policy.max_families} families · ${result.policy.max_sensitivity_variants_per_family} sensitivities/family · ${result.policy.max_validation_candidates} validation candidates`} />
          <Metric label="Surviving artifacts" value={`${theses.length} theses · ${strategyFamilies.length} executable families · ${result.validation_candidates.length} validation candidates`} />
        </dl>
        {validations.length > 0 && (
          <div className="mt-4 border-t border-current/20 pt-4">
            <h2 className="text-sm font-medium">Validation summary</h2>
            <p className="mt-1 text-sm">{validations.length} {validations.length === 1 ? 'strategy was' : 'strategies were'} evaluated independently. No automatic winner was chosen.</p>
            <div className="mt-3 flex flex-wrap gap-2 text-xs">
              {VERDICT_ORDER.map((outcome) => (
                <span key={outcome} className="rounded bg-zinc-950/50 px-2 py-1">{outcome.replaceAll('_', ' ')}: {verdictCounts[outcome] ?? 0}</span>
              ))}
            </div>
          </div>
        )}
        {result.limitations.length > 0 && <div className="mt-4"><h2 className="text-sm font-medium">Limitations</h2><List items={result.limitations} /></div>}
      </section>

      {result.thesis_records.length > 0 && (
        <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="font-medium text-zinc-100">Theses</h2>
          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            {theses.map((thesis) => (
              <article key={thesis.thesis_id} className="rounded border border-zinc-800 bg-zinc-950/60 p-4">
                <h3 className="font-medium text-indigo-200">{thesis.claim}</h3>
                <p className="mt-2 text-sm text-zinc-300">{thesis.mechanism}</p>
                <p className="mt-2 text-sm text-zinc-400">{thesis.rationale}</p>
                <div className="mt-3 grid gap-3 md:grid-cols-2">
                  <div><h4 className="text-xs font-medium text-emerald-200">Supporting evidence</h4><List items={thesis.supporting_evidence} /></div>
                  <div><h4 className="text-xs font-medium text-amber-200">Conflicting evidence</h4><List items={thesis.conflicting_evidence} /></div>
                </div>
                <div className="mt-3"><h4 className="text-xs font-medium text-zinc-400">Falsification criteria</h4><List items={thesis.falsification_criteria} /></div>
              </article>
            ))}
            {result.thesis_records.filter((record) => !record.thesis).map((record) => <article key={record.slot_id} className="rounded border border-amber-900 bg-amber-950/20 p-4"><h3 className="font-medium text-amber-200">Rejected thesis proposal</h3><List items={record.errors} /></article>)}
          </div>
        </section>
      )}

      {result.strategy_records.length > 0 && (
        <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="font-medium text-zinc-100">Strategy families</h2>
          <div className="mt-3 space-y-3">{strategyFamilies.map((family) => <StrategyFamilyCard key={family.family_id} family={family} />)}</div>
          {result.strategy_records.flatMap((record) => record.family_records).filter((record) => !record.family).map((record) => <div key={record.slot_id} className="mt-3 rounded border border-amber-900 bg-amber-950/20 p-3"><p className="text-sm text-amber-200">Rejected family proposal</p><List items={record.errors} /></div>)}
        </section>
      )}

      <DiscoveryView result={result} />

      {result.selection && (
        <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="font-medium text-zinc-100">Discovery-selected validation baselines</h2>
          <p className="mt-1 text-xs text-zinc-500">Selection: {result.selection.method.replaceAll('_', ' ')}{result.selection.fallback_reason ? ` — ${result.selection.fallback_reason}` : ''}</p>
          <div className="mt-3 space-y-3">
            {result.selection.selections.map((selection) => (
              <article key={selection.candidate_id} className="rounded border border-zinc-800 bg-zinc-950/60 p-3">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-mono text-sm text-zinc-200">{selection.candidate_id}</span>
                  <span className="font-mono text-xs text-zinc-500">{selection.family_id}</span>
                </div>
                {selection.reasons.map((reason, index) => (
                  <div key={`${selection.candidate_id}-${index}`} className="mt-3 text-sm">
                    <p className="text-zinc-200">{reason.text}</p>
                    <p className="mt-1 font-mono text-xs text-zinc-500">{reason.evidence_refs.join(', ')}</p>
                  </div>
                ))}
              </article>
            ))}
          </div>
        </section>
      )}

      {result.validation_candidates.length > 0 && (
        <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="font-medium text-zinc-100">Frozen validation baselines</h2>
          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            {result.validation_candidates.map((candidate) => (
              <article key={candidate.hypothesis.hypothesis_id} className="rounded border border-zinc-800 bg-zinc-950/60 p-3">
                <h3 className="font-medium text-indigo-200">{candidate.hypothesis.hypothesis_id}</h3>
                <p className="mt-2 text-sm text-zinc-300">{candidate.hypothesis.thesis}</p>
                <p className="mt-2 text-xs text-zinc-500">{candidate.discovery_lineage.selected_candidate_id} · {candidate.discovery_lineage.family_id}</p>
                {candidate.parameter_variants.length > 0 && <p className="mt-2 text-xs text-zinc-400">Sensitivity variants: {candidate.parameter_variants.map((variant) => variant.variant_id).join(', ')}</p>}
              </article>
            ))}
          </div>
        </section>
      )}

      {validations.length > 0 && (
        <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="font-medium text-zinc-100">Validated strategies</h2>
          <div className="mt-3 space-y-4">
            {validations.map((validation) => (
              <article key={validation.hypothesis_id} className="rounded border border-zinc-800 bg-zinc-950/40 p-4">
                <div className="flex flex-wrap items-center gap-3">
                  <h3 className="font-mono text-sm text-zinc-100">{validation.hypothesis_id}</h3>
                  <span className="rounded bg-violet-950 px-2 py-1 text-xs text-violet-200">{validation.result.verdict.outcome}</span>
                </div>
                <p className="mt-3 whitespace-pre-wrap text-sm text-zinc-300">{validation.result.verdict.reasoning}</p>
                <ValidationResultView result={validation.result} />
              </article>
            ))}
          </div>
        </section>
      )}

      <details className="rounded border border-zinc-800 bg-zinc-900/30 p-4">
        <summary className="cursor-pointer text-sm text-zinc-300">View canonical Research campaign JSON</summary>
        <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap rounded bg-black/40 p-3 text-xs text-zinc-300">{formatJson(result)}</pre>
      </details>
    </div>
  )
}
