import type { ReactNode } from 'react'

import type { BacktestMetrics, ScalarParameter } from '@/api/runtimeTypes'
import { Card } from '@/components/ui'
import { DisclosureSummary } from '../DisclosureSummary'
import { formatNumber, formatPercent } from './reportFormatters'

export function Metric({
  label,
  value,
  mono = false,
}: {
  label: string
  value: ReactNode
  mono?: boolean
}) {
  return (
    <div className="min-w-0 rounded-lg border border-border bg-surface-subtle/60 px-3 py-3">
      <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">{label}</dt>
      <dd className={`mt-1 break-words text-sm font-semibold text-content ${mono ? 'font-mono text-xs' : ''}`}>
        {value}
      </dd>
    </div>
  )
}

export function ReportSection({
  id,
  title,
  description,
  trailing,
  children,
}: {
  id: string
  title: string
  description?: string
  trailing?: ReactNode
  children: ReactNode
}) {
  return (
    <Card id={id} className="scroll-mt-20 overflow-hidden">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div>
          <h3 className="text-base font-semibold text-content">{title}</h3>
          {description ? <p className="mt-1 text-xs leading-5 text-content-muted">{description}</p> : null}
        </div>
        {trailing}
      </header>
      <div className="p-5">{children}</div>
    </Card>
  )
}

export function StatusPill({
  children,
  tone = 'neutral',
}: {
  children: ReactNode
  tone?: 'neutral' | 'success' | 'warning' | 'danger' | 'primary'
}) {
  const toneClass = {
    neutral: 'border-border-strong bg-surface-subtle text-content-secondary',
    success: 'border-success-border bg-success-soft text-success',
    warning: 'border-warning-border bg-warning-soft text-warning',
    danger: 'border-danger-border bg-danger-soft text-danger',
    primary: 'border-primary-border bg-primary-soft text-primary',
  }[tone]

  return (
    <span className={`inline-flex rounded-full border px-2.5 py-1 text-[11px] font-semibold ${toneClass}`}>
      {children}
    </span>
  )
}

export function TextList({
  items,
  empty = 'None reported.',
  tone = 'default',
}: {
  items: string[]
  empty?: string
  tone?: 'default' | 'success' | 'warning'
}) {
  if (items.length === 0) return <p className="text-sm text-content-muted">{empty}</p>
  const marker = tone === 'success'
    ? 'marker:text-success'
    : tone === 'warning' ? 'marker:text-warning' : 'marker:text-content-subtle'

  return (
    <ul className={`list-disc space-y-1.5 pl-5 text-sm leading-6 text-content-secondary ${marker}`}>
      {items.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}
    </ul>
  )
}

export function ReferenceList({ items }: { items: string[] }) {
  if (items.length === 0) return <span className="text-content-subtle">None</span>
  return (
    <span className="flex flex-wrap gap-1.5">
      {items.map((item) => (
        <span key={item} className="rounded bg-primary-soft px-2 py-0.5 font-mono text-[10px] font-semibold text-primary">
          {item}
        </span>
      ))}
    </span>
  )
}

export function ParameterTable({ parameters }: { parameters: Record<string, ScalarParameter> }) {
  const entries = Object.entries(parameters)
  if (entries.length === 0) return <p className="text-sm text-content-muted">No parameters.</p>

  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full min-w-[34rem] text-left text-xs">
        <thead className="bg-surface-subtle text-content-muted">
          <tr>
            <th className="px-3 py-2.5 font-semibold">Parameter</th>
            <th className="px-3 py-2.5 font-semibold">Value</th>
            <th className="px-3 py-2.5 font-semibold">Unit</th>
            <th className="px-3 py-2.5 font-semibold">Description</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {entries.map(([name, parameter]) => (
            <tr key={name}>
              <td className="px-3 py-2.5 font-mono font-semibold text-content">{name}</td>
              <td className="px-3 py-2.5 font-mono text-content-secondary">{String(parameter.value)}</td>
              <td className="px-3 py-2.5 text-content-muted">{parameter.unit ?? '—'}</td>
              <td className="px-3 py-2.5 text-content-secondary">{parameter.description}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function BacktestMetricsGrid({ metrics }: { metrics: BacktestMetrics }) {
  return (
    <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
      <Metric label="Total return" value={formatPercent(metrics.total_return_pct)} />
      <Metric label="CAGR" value={formatPercent(metrics.cagr_pct)} />
      <Metric label="Sharpe" value={formatNumber(metrics.sharpe_ratio)} />
      <Metric label="Sortino" value={formatNumber(metrics.sortino_ratio)} />
      <Metric label="Calmar" value={formatNumber(metrics.calmar_ratio)} />
      <Metric label="Max drawdown" value={formatPercent(metrics.max_drawdown_pct)} />
      <Metric label="Annual volatility" value={formatPercent(metrics.annualized_volatility_pct)} />
      <Metric label="Downside deviation" value={formatPercent(metrics.downside_deviation_pct)} />
      <Metric label="Worst day" value={formatPercent(metrics.worst_day_return_pct)} />
      <Metric label="Win rate" value={formatPercent(metrics.win_rate_pct)} />
      <Metric label="Profit factor" value={String(metrics.profit_factor)} />
      <Metric label="Trades" value={metrics.num_trades} />
      <Metric label="Average holding" value={`${formatNumber(metrics.avg_holding_days)} days`} />
    </dl>
  )
}

export function CodeDisclosure({
  title,
  code,
  metadata,
}: {
  title: string
  code: string
  metadata?: ReactNode
}) {
  return (
    <details className="group overflow-hidden rounded-lg border border-border bg-canvas">
      <DisclosureSummary className="px-4 py-3">
        <span className="text-xs font-semibold text-content-secondary">{title}</span>
      </DisclosureSummary>
      <div className="border-t border-border p-4">
        {metadata ? <div className="mb-4">{metadata}</div> : null}
        <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg bg-content px-4 py-3 font-mono text-xs leading-5 text-surface">
          {code}
        </pre>
      </div>
    </details>
  )
}

export function JsonDisclosure({
  title,
  value,
}: {
  title: string
  value: unknown
}) {
  return (
    <details className="group overflow-hidden rounded-lg border border-border bg-canvas">
      <DisclosureSummary className="px-4 py-3">
        <span className="text-xs font-semibold text-content-secondary">{title}</span>
      </DisclosureSummary>
      <div className="border-t border-border p-4">
        <pre className="max-h-[32rem] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-content px-4 py-3 font-mono text-xs leading-5 text-surface">
          {JSON.stringify(value, null, 2)}
        </pre>
      </div>
    </details>
  )
}
