import { lazy, Suspense, useMemo, type ReactNode } from 'react'

import { DisclosureSummary } from './DisclosureSummary'
import { buildEvidenceChartModel } from './evidenceChartModel'

const LazyEvidenceChart = lazy(() => import('./EvidenceChart').then((module) => ({
  default: module.EvidenceChart,
})))

export interface ClaimEvidenceItem {
  reference: string
  data?: unknown
  type?: string
  observationEndDate?: string
  relationship?: 'supporting' | 'conflicting' | 'cited'
  metadata?: Record<string, unknown>
  unavailableMessage?: string
}

export interface EvidenceBackedClaim {
  id: string
  text: string
  evidence: ClaimEvidenceItem[]
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isScalar(value: unknown): value is string | number | boolean | null {
  return value === null || ['string', 'number', 'boolean'].includes(typeof value)
}

function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value)
    return url.protocol === 'http:' || url.protocol === 'https:'
  } catch {
    return false
  }
}

function humanizeKey(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replaceAll('_', ' ')
    .replace(/^./, (character) => character.toUpperCase())
}

function ScalarValue({ value }: { value: string | number | boolean | null }) {
  if (value === null) return <span className="text-content-subtle">Not provided</span>
  if (typeof value === 'string' && isHttpUrl(value)) {
    return (
      <a
        href={value}
        target="_blank"
        rel="noreferrer"
        className="break-all font-medium text-primary underline decoration-primary-border underline-offset-2 hover:decoration-primary"
      >
        {value}
      </a>
    )
  }
  if (typeof value === 'boolean') return <span>{value ? 'Yes' : 'No'}</span>
  return <span className="whitespace-pre-wrap break-words">{String(value)}</span>
}

function FlatRecordTable({ rows }: { rows: Record<string, unknown>[] }) {
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))]
  return (
    <div className="max-h-80 overflow-auto rounded-lg border border-border bg-surface">
      <table className="w-full min-w-max text-left text-xs">
        <thead className="sticky top-0 bg-surface-subtle text-content-muted">
          <tr>
            {columns.map((column) => (
              <th key={column} className="px-3 py-2.5 font-semibold">{humanizeKey(column)}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {columns.map((column) => (
                <td key={column} className="max-w-80 px-3 py-2.5 align-top text-content-secondary">
                  <ScalarValue value={(row[column] ?? null) as string | number | boolean | null} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function EvidenceValue({ value, depth = 0 }: { value: unknown; depth?: number }): ReactNode {
  if (isScalar(value)) return <ScalarValue value={value} />

  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-content-subtle">No values reported.</span>
    if (value.every(isScalar)) {
      return (
        <ul className="list-disc space-y-1.5 pl-5 marker:text-content-subtle">
          {value.map((item, index) => <li key={index}><ScalarValue value={item} /></li>)}
        </ul>
      )
    }
    if (value.every(isRecord) && value.every((row) => Object.values(row).every(isScalar))) {
      return <FlatRecordTable rows={value} />
    }
    return (
      <div className="space-y-2">
        {value.map((item, index) => (
          <section key={index} className="rounded-lg border border-border bg-surface px-3 py-2.5">
            <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-content-muted">Item {index + 1}</p>
            <EvidenceValue value={item} depth={depth + 1} />
          </section>
        ))}
      </div>
    )
  }

  if (!isRecord(value)) return <span className="text-content-subtle">Unsupported evidence value.</span>
  const entries = Object.entries(value)
  if (entries.length === 0) return <span className="text-content-subtle">No additional details were retained.</span>

  return (
    <dl className={`grid gap-3 ${depth === 0 ? 'sm:grid-cols-2' : ''}`}>
      {entries.map(([key, item]) => {
        const isQuote = /quote|excerpt|snippet/i.test(key) && typeof item === 'string'
        return (
          <div
            key={key}
            className={`${isQuote || !isScalar(item) ? 'sm:col-span-2' : ''} min-w-0 rounded-lg border border-border bg-surface px-3 py-2.5`}
          >
            <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">{humanizeKey(key)}</dt>
            <dd className={`mt-1.5 text-xs leading-5 text-content-secondary ${isQuote ? 'border-l-2 border-primary-border pl-3 italic' : ''}`}>
              <EvidenceValue value={item} depth={depth + 1} />
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

function EvidencePresentation({ value, type }: { value: unknown; type?: string }) {
  const chart = useMemo(() => buildEvidenceChartModel(value, type), [type, value])

  if (type === 'metric_card' && isScalar(value)) {
    return (
      <div className="rounded-lg border border-primary-border bg-primary-soft/50 px-4 py-4">
        <p className="text-[10px] font-semibold uppercase tracking-wide text-primary">Observed value</p>
        <div className="mt-1 text-xl font-semibold tracking-tight text-content"><ScalarValue value={value} /></div>
      </div>
    )
  }

  if (!chart) return <EvidenceValue value={value} />

  return (
    <div className="space-y-3">
      <Suspense fallback={<div className="h-64 animate-pulse rounded-lg border border-border bg-surface-subtle" />}>
        <LazyEvidenceChart model={chart} />
      </Suspense>
      <details className="group overflow-hidden rounded-lg border border-border bg-surface">
        <DisclosureSummary className="px-3 py-2.5">
          <span className="text-xs font-semibold text-content-secondary">Structured evidence details</span>
        </DisclosureSummary>
        <div className="border-t border-border p-3">
          <EvidenceValue value={value} />
        </div>
      </details>
    </div>
  )
}

function relationshipLabel(relationship: ClaimEvidenceItem['relationship']): string | null {
  if (relationship === 'supporting') return 'Supporting'
  if (relationship === 'conflicting') return 'Conflicting'
  return null
}

function EvidenceItem({ item }: { item: ClaimEvidenceItem }) {
  const relationship = relationshipLabel(item.relationship)
  const relationshipClass = item.relationship === 'supporting'
    ? 'border-success-border bg-success-soft text-success'
    : 'border-warning-border bg-warning-soft text-warning'

  return (
    <section className="overflow-hidden rounded-lg border border-border bg-canvas">
      <header className="flex flex-wrap items-start justify-between gap-2 border-b border-border bg-surface-subtle/60 px-3 py-2.5">
        <div className="min-w-0">
          <p className="break-all font-mono text-[10px] font-semibold text-primary">{item.reference}</p>
          {item.type ? <p className="mt-1 text-[10px] uppercase tracking-wide text-content-muted">{humanizeKey(item.type)}</p> : null}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          {relationship ? (
            <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${relationshipClass}`}>
              {relationship}
            </span>
          ) : null}
          {item.observationEndDate ? (
            <span className="rounded-full border border-border bg-surface px-2 py-0.5 text-[10px] text-content-muted">
              Observed {item.observationEndDate}
            </span>
          ) : null}
        </div>
      </header>
      <div className="max-h-[32rem] overflow-auto p-3 text-xs leading-5 text-content-secondary">
        {item.data === undefined
          ? <p className="text-content-muted">{item.unavailableMessage ?? 'This reference is valid, but its structured evidence payload is not available.'}</p>
          : <EvidencePresentation value={item.data} type={item.type} />}
        {item.metadata && Object.keys(item.metadata).length > 0 ? (
          <div className="mt-3 border-t border-border pt-3">
            <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-content-muted">Evidence metadata</p>
            <EvidenceValue value={item.metadata} />
          </div>
        ) : null}
      </div>
    </section>
  )
}

export function ClaimEvidenceDisclosure({
  evidence,
  emptyMessage = 'No evidence references were attached to this claim.',
}: {
  evidence: ClaimEvidenceItem[]
  emptyMessage?: string
}) {
  if (evidence.length === 0) {
    return <p className="mt-3 text-xs leading-5 text-content-muted">{emptyMessage}</p>
  }

  const availableCount = evidence.filter((item) => item.data !== undefined).length
  return (
    <details className="group mt-4 overflow-hidden rounded-lg border border-border bg-canvas">
      <DisclosureSummary
        className="px-3 py-2.5"
        trailing={(
          <span className="rounded-full bg-primary-soft px-2 py-0.5 text-[10px] font-semibold text-primary">
            {availableCount}/{evidence.length}
          </span>
        )}
      >
        <span>
          <span className="block text-xs font-semibold text-content-secondary">View evidence</span>
          <span className="mt-0.5 block text-[10px] text-content-muted">
            {evidence.length} linked {evidence.length === 1 ? 'item' : 'items'}
          </span>
        </span>
      </DisclosureSummary>
      <div className="space-y-2 border-t border-border bg-surface-subtle/30 p-3">
        {evidence.map((item, index) => (
          <EvidenceItem key={`${item.reference}-${index}`} item={item} />
        ))}
      </div>
    </details>
  )
}

export function ClaimEvidenceList({
  claims,
  emptyMessage = 'No claims were reported.',
}: {
  claims: EvidenceBackedClaim[]
  emptyMessage?: string
}) {
  if (claims.length === 0) return <p className="text-sm leading-6 text-content-muted">{emptyMessage}</p>

  return (
    <div className="space-y-3">
      {claims.map((claim) => (
        <article key={claim.id} className="rounded-xl border border-border bg-surface-subtle/40 p-4">
          <span className="font-mono text-[10px] font-semibold text-primary">{claim.id}</span>
          <p className="mt-2 whitespace-pre-wrap break-words text-sm font-medium leading-6 text-content">{claim.text}</p>
          <ClaimEvidenceDisclosure evidence={claim.evidence} />
        </article>
      ))}
    </div>
  )
}
