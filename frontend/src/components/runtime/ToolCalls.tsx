import type { WorkflowToolCall } from '@/api/runtimeWorkflowTypes'
import { Badge, Card } from '@/components/ui'
import { DisclosureSummary } from './DisclosureSummary'

const TOOL_STATUS = {
  completed: { label: 'Completed', tone: 'success' },
  running: { label: 'Running', tone: 'primary' },
  unresolved: { label: 'Result unavailable', tone: 'warning' },
} as const

function DataBlock({ label, value }: { label: string; value: string | null }) {
  if (!value) return null
  return (
    <div>
      <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.13em] text-content-muted">{label}</p>
      <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-canvas px-3 py-2.5 font-mono text-xs leading-5 text-content-secondary">
        {value}
      </pre>
    </div>
  )
}

export function ToolCalls({ tools }: { tools: WorkflowToolCall[] }) {
  if (tools.length === 0) return null

  return (
    <Card className="overflow-hidden">
      <details className="group/outer">
        <DisclosureSummary
          className="px-5 py-4"
          trailing={<Badge>{tools.length} {tools.length === 1 ? 'call' : 'calls'}</Badge>}
          chevronScope="outer"
        >
          <span>
            <span className="block text-sm font-semibold text-content">Tools</span>
            <span className="mt-1 block text-xs font-normal text-content-muted">Optional execution details</span>
          </span>
        </DisclosureSummary>
        <div className="space-y-3 border-t border-border p-4">
          {tools.map((tool) => (
            <details key={tool.id} className="group rounded-xl border border-border bg-surface-subtle/50">
              <DisclosureSummary
                className="px-4 py-3"
                trailing={(
                  <Badge tone={TOOL_STATUS[tool.status].tone}>
                    {TOOL_STATUS[tool.status].label}
                  </Badge>
                )}
              >
                <span className="font-mono text-sm font-semibold text-content">{tool.name}</span>
              </DisclosureSummary>
              <div className="space-y-3 border-t border-border px-4 py-3">
                <DataBlock label="Input" value={tool.input} />
                <DataBlock label="Result" value={tool.result} />
                {tool.status === 'unresolved' && !tool.result ? (
                  <p className="text-xs leading-5 text-content-muted">
                    The job finished before a terminal result for this call was retained in the trace.
                  </p>
                ) : null}
              </div>
            </details>
          ))}
        </div>
      </details>
    </Card>
  )
}
