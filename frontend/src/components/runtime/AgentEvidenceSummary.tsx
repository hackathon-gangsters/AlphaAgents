import { useMemo } from 'react'

import type { WorkflowToolCall } from '@/api/runtimeWorkflowTypes'
import { Card } from '@/components/ui'
import { extractEvidenceMetrics, formatEvidenceValue } from './evidenceMetrics'

const MAX_METRIC_CARDS = 6
const MAX_PERCENTAGE_BARS = 8

export function AgentEvidenceSummary({ tools }: { tools: WorkflowToolCall[] }) {
  const metrics = useMemo(() => extractEvidenceMetrics(tools), [tools])
  const percentageMetrics = metrics.filter((metric) => metric.percent).slice(0, MAX_PERCENTAGE_BARS)
  const largestPercentage = Math.max(...percentageMetrics.map((metric) => Math.abs(metric.value)), 1)

  if (metrics.length === 0) return null

  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">Evidence overview</h3>
        <p className="mt-1 text-xs text-content-muted">
          Structured measurements reported by this analyst&apos;s tools.
        </p>
      </div>
      <div className="space-y-6 p-5">
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {metrics.slice(0, MAX_METRIC_CARDS).map((metric) => (
            <div key={metric.id} className="rounded-lg border border-border bg-surface-subtle/60 px-3 py-3">
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                {metric.label}
              </dt>
              <dd className="mt-1 text-base font-semibold text-content">{formatEvidenceValue(metric)}</dd>
            </div>
          ))}
        </dl>

        {percentageMetrics.length >= 2 ? (
          <div>
            <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-content-muted">
              Reported percentages
            </h4>
            <div className="space-y-3 rounded-lg border border-border bg-canvas px-4 py-4">
              {percentageMetrics.map((metric) => (
                <div
                  key={`chart-${metric.id}`}
                  className="grid grid-cols-[8rem_minmax(0,1fr)_4rem] items-center gap-3 text-xs"
                >
                  <span className="truncate text-content-muted" title={metric.label}>{metric.label}</span>
                  <div className="h-2 overflow-hidden rounded-full bg-border">
                    <div
                      className={`h-full rounded-full ${metric.value < 0 ? 'bg-danger' : 'bg-primary'}`}
                      style={{ width: `${Math.max((Math.abs(metric.value) / largestPercentage) * 100, 2)}%` }}
                    />
                  </div>
                  <span className={`text-right font-mono ${metric.value < 0 ? 'text-danger' : 'text-content-secondary'}`}>
                    {metric.value.toFixed(2)}%
                  </span>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </Card>
  )
}
