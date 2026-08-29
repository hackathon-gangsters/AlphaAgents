import { lazy, Suspense } from 'react'
import { Card } from '@/components/ui'
import type { AnalysisNotebookPayload, DataExplorationPayload } from '@/types/artifact'
import { renderMarkdownBody } from '@/utils/renderMarkdown'
import { parseJsonText } from '@/utils/structuredText'

const AnalysisNotebookView = lazy(() => import('@/components/artifacts/AnalysisNotebookView').then((module) => ({
  default: module.AnalysisNotebookView,
})))

const DataExplorationView = lazy(() => import('@/components/artifacts/DataExplorationView').then((module) => ({
  default: module.DataExplorationView,
})))

interface AgentOutputProps {
  title?: string
  output: string | null
  error?: string | null
  running: boolean
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isNotebookPayload(value: unknown): value is AnalysisNotebookPayload {
  return isRecord(value) && Array.isArray(value.blocks)
}

function isDataExplorationPayload(value: unknown): value is DataExplorationPayload {
  return isRecord(value)
    && Array.isArray(value.metrics)
    && Array.isArray(value.priceTrend)
    && Array.isArray(value.returnsDistribution)
    && Array.isArray(value.volatilitySeries)
    && Array.isArray(value.topMovers)
}

export function AgentOutput({ title = 'Output', output, error, running }: AgentOutputProps) {
  const json = parseJsonText(output)
  const notebook = isNotebookPayload(json) ? json : null
  const dataExploration = isDataExplorationPayload(json) ? json : null

  return (
    <Card className="overflow-hidden">
      <div className="border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">{title}</h3>
      </div>
      <div className="p-5">
        {error ? <p className="whitespace-pre-wrap text-sm leading-6 text-danger">{error}</p> : null}
        {!error && notebook ? (
          <Suspense fallback={<p className="text-sm text-content-muted">Loading structured report…</p>}>
            <AnalysisNotebookView payload={notebook} />
          </Suspense>
        ) : null}
        {!error && dataExploration ? (
          <Suspense fallback={<p className="text-sm text-content-muted">Loading visualization…</p>}>
            <DataExplorationView payload={dataExploration} />
          </Suspense>
        ) : null}
        {!error && json && !notebook && !dataExploration ? (
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border border-border bg-canvas p-4 font-mono text-xs leading-5 text-content-secondary">
            {JSON.stringify(json, null, 2)}
          </pre>
        ) : null}
        {!error && output && !json ? (
          <div className="space-y-2 text-sm leading-6 text-content-secondary">{renderMarkdownBody(output)}</div>
        ) : null}
        {!error && !output ? (
          <div className="flex items-center gap-2 text-sm text-content-muted">
            {running ? <span className="size-2 animate-pulse rounded-full bg-primary" /> : null}
            <span>{running ? 'Output will appear when this stage reports a result.' : 'No output was reported.'}</span>
          </div>
        ) : null}
      </div>
    </Card>
  )
}
