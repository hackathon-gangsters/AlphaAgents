import type { WorkflowToolCall } from '@/api/runtimeWorkflowTypes'
import { Badge, Card } from '@/components/ui'
import { DisclosureSummary } from './DisclosureSummary'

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
      <div className="border-b border-border px-5 py-4">
        <h3 className="text-sm font-semibold text-content">Tools</h3>
      </div>
      <div className="space-y-3 p-4">
        {tools.map((tool) => (
          <details key={tool.id} className="group rounded-xl border border-border bg-surface-subtle/50" open={tools.length === 1}>
            <DisclosureSummary
              className="px-4 py-3"
              trailing={(
                <Badge tone={tool.status === 'completed' ? 'success' : 'primary'}>
                  {tool.status === 'completed' ? 'Completed' : 'Running'}
                </Badge>
              )}
            >
              <span className="font-mono text-sm font-semibold text-content">{tool.name}</span>
            </DisclosureSummary>
            <div className="space-y-3 border-t border-border px-4 py-3">
              <DataBlock label="Input" value={tool.input} />
              <DataBlock label="Result" value={tool.result} />
            </div>
          </details>
        ))}
      </div>
    </Card>
  )
}
