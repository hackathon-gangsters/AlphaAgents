import { useUiStore } from '@/store/uiStore'
import type { ProcessPayload, ResearchArtifact } from '@/types/artifact'

const typeLabel: Record<string, string> = {
  data_exploration: 'Data',
  strategy_plan: 'Strategy',
  backtest: 'Backtest',
  advisor: 'Advisor',
  diagnostics: 'Diagnostics',
  comparison: 'Comparison',
  analysis_notebook: 'Notebook',
  post_backtest_analysis: 'Post-Backtest',
  process: 'Process',
}

const typeTone: Record<string, { label: string; active: string; dot: string }> = {
  data_exploration: {
    label: 'text-sky-300/80',
    active: '',
    dot: 'bg-sky-400/90',
  },
  strategy_plan: {
    label: 'text-violet-300/80',
    active: '',
    dot: 'bg-violet-400/90',
  },
  backtest: {
    label: 'text-emerald-300/80',
    active: '',
    dot: 'bg-emerald-400/90',
  },
  advisor: {
    label: 'text-amber-300/80',
    active: '',
    dot: 'bg-amber-400/90',
  },
  diagnostics: {
    label: 'text-rose-300/80',
    active: '',
    dot: 'bg-rose-400/90',
  },
  comparison: {
    label: 'text-cyan-300/80',
    active: '',
    dot: 'bg-cyan-400/90',
  },
  analysis_notebook: {
    label: 'text-indigo-300/80',
    active: '',
    dot: 'bg-indigo-400/90',
  },
  post_backtest_analysis: {
    label: 'text-teal-300/80',
    active: '',
    dot: 'bg-teal-400/90',
  },
  process: {
    label: 'text-orange-300/80',
    active: '',
    dot: 'bg-orange-400/90',
  },
}

const DEFAULT_TONE = {
  label: 'text-zinc-500',
  active: '',
  dot: 'bg-zinc-400/90',
} as const

const ACTIVE_ARTIFACT_CLASS =
  'border-zinc-700 bg-zinc-900/80 text-zinc-100 ring-1 ring-zinc-700/40'

const getArtifactDisplayTitle = (type: string, title: string): string => {
  const label = typeLabel[type]
  if (!label) return title

  const normalizedTitle = title.toLowerCase()
  const normalizedPrefix = `${label.toLowerCase()} - `

  return normalizedTitle.startsWith(normalizedPrefix) ? title.slice(normalizedPrefix.length) : title
}

const isArtifactProcessing = (artifact: ResearchArtifact): boolean => {
  if (artifact.type !== 'process') return false

  const processPayload = artifact.payload as ProcessPayload
  return processPayload.status === 'running'
}

export function LeftSidebar() {
  const artifacts = useUiStore((state) => state.artifacts)
  const activeArtifactId = useUiStore((state) => state.activeArtifactId)
  const setActiveArtifact = useUiStore((state) => state.setActiveArtifact)

  return (
    <aside className="flex h-full min-h-0 flex-col border-r border-zinc-800/90 bg-zinc-950 p-4">
      <button
        type="button"
        onClick={() => window.location.reload()}
        aria-label="Return to main page"
        className="mt-3 cursor-pointer pl-1 text-left transition-opacity hover:opacity-90"
      >
        <p className="text-base font-bold uppercase tracking-[0.14em] text-[#ff6800]">Alpha Agents</p>
        <p className="mt-0.5 text-sm font-semibold uppercase tracking-[0.16em] text-[#ffd0bd]">
          Research Session
        </p>
      </button>
      <div className="mt-5 flex-1 space-y-2 overflow-y-auto pr-1">
        {artifacts.map((artifact) => {
          const isProcessing = isArtifactProcessing(artifact)
          const tone = typeTone[artifact.type] ?? DEFAULT_TONE

          return (
            <button
              key={artifact.id}
              type="button"
              onClick={() => setActiveArtifact(artifact.id)}
              className={`w-full rounded-lg border px-3 py-3 text-left transition-colors ${
                activeArtifactId === artifact.id
                  ? ACTIVE_ARTIFACT_CLASS
                  : 'border-transparent bg-transparent text-zinc-300 hover:border-zinc-800 hover:bg-zinc-900/60'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span aria-hidden="true" className={`inline-block size-1.5 rounded-full ${tone.dot}`} />
                  <p className={`text-[11px] font-semibold uppercase tracking-[0.14em] ${tone.label}`}>
                    {typeLabel[artifact.type]}
                  </p>
                </div>
                {isProcessing ? (
                  <span
                    aria-label="Processing"
                    title="Processing"
                    className={`inline-block size-1.5 animate-pulse rounded-full ${tone.dot}`}
                  >
                    <span className="sr-only">Processing</span>
                  </span>
                ) : null}
              </div>
              <p className="mt-1 text-sm font-medium text-zinc-100">
                {getArtifactDisplayTitle(artifact.type, artifact.title)}
              </p>
            </button>
          )
        })}
      </div>
    </aside>
  )
}
