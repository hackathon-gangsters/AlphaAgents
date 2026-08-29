import type { NodeRunState, WorkflowNode } from '@/features/workflow-demo/types'

const KIND_LABEL: Record<WorkflowNode['kind'], string> = {
  agent: 'Agent',
  deterministic: 'Deterministic',
  artifact: 'Artifact',
}

function formatDuration(state: NodeRunState): string | null {
  if (state.startedAtMs === undefined) return null
  const end = state.completedAtMs ?? state.events.at(-1)?.atMs
  if (end === undefined) return null
  return `${Math.max(0, (end - state.startedAtMs) / 1000).toFixed(1)}s`
}

export function WorkflowNodeCard({
  node,
  state,
  isSelected,
  onSelect,
}: {
  node: WorkflowNode
  state: NodeRunState
  isSelected: boolean
  onSelect: (nodeId: string) => void
}) {
  const latestEvent = state.events.at(-1)
  const duration = formatDuration(state)

  return (
    <button
      type="button"
      className={`demo-node-card demo-node-card--${state.status} ${isSelected ? 'is-selected' : ''}`}
      onClick={() => onSelect(node.id)}
      aria-pressed={isSelected}
    >
      <span className="demo-node-card__topline">
        <span className="demo-node-card__kind">{KIND_LABEL[node.kind]}</span>
        <span className={`demo-status demo-status--${state.status}`}>{state.status}</span>
      </span>
      <span className="demo-node-card__label">{node.label}</span>
      <span className="demo-node-card__activity">
        {latestEvent?.text ?? 'Waiting for this stage to begin.'}
      </span>
      <span className="demo-node-card__meta">
        {state.tools.length > 0 ? `${state.tools.length} tool${state.tools.length === 1 ? '' : 's'}` : 'No tools'}
        {duration ? ` · ${duration}` : ''}
        {state.warnings.length > 0 ? ' · Warning' : ''}
      </span>
    </button>
  )
}
