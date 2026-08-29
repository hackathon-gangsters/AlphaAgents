import { useEffect, useRef, useState } from 'react'
import type { AnalysisStage, AnalysisToolCall } from '@/store/uiStore'
import { useUiStore } from '@/store/uiStore'

const TOOL_LABELS: Record<string, string> = {
  get_available_filters: 'Discovering filters',
  get_symbols: 'Resolving symbols',
  get_price_summary: 'Fetching price data',
  get_schema: 'Inspecting analysis store',
  execute_python_code: 'Running analysis code',
  plot: 'Creating visualization',
}

const STAGE_DISPLAY_LABELS: Record<string, string> = {
  data: 'Evidence Collection',
  chart: 'Chart Analysis',
  outline: 'Report Structuring',
  conflicts: 'Conflict Resolution',
  narrative: 'Final Synthesis',
}

const SECTION_STYLES = {
  thinking: {
    container: 'border-border/60 bg-surface/30',
    label: 'text-violet-300/85',
    preview: 'text-content-muted',
    icon: 'text-violet-300/80',
  },
  output: {
    container: 'border-border/60 bg-surface/30',
    label: 'text-emerald-300/85',
    preview: 'text-content-muted',
    icon: 'text-emerald-300/80',
  },
} as const

type SectionTone = keyof typeof SECTION_STYLES

function renderInlineMarkdown(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return parts.map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={`${part}-${index}`} className="font-semibold text-content">
          {part.slice(2, -2)}
        </strong>
      )
    }
    return <span key={`${part}-${index}`}>{part}</span>
  })
}

function StageIcon({ status }: { status: AnalysisStage['status'] }) {
  if (status === 'running') {
    return (
      <span className="inline-block size-4 animate-spin rounded-full border-2 border-border-emphasis border-t-emerald-400" />
    )
  }
  if (status === 'complete') {
    return (
      <span className="inline-flex size-4 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-400">
        <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
          <path d="M2.5 6L5 8.5L9.5 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </span>
    )
  }
  if (status === 'failed') {
    return (
      <span className="inline-flex size-4 items-center justify-center rounded-full bg-rose-500/20 text-rose-400">
        <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
          <path d="M3 3L9 9M9 3L3 9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
        </svg>
      </span>
    )
  }
  if (status === 'rewind') {
    return (
      <span className="inline-flex size-4 items-center justify-center rounded-full bg-amber-500/20 text-amber-400">
        <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
          <path d="M9 6H3M3 6L5.5 3.5M3 6L5.5 8.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </span>
    )
  }
  return <span className="inline-block size-4 rounded-full border-2 border-border-strong" />
}

function ToolCallRow({ call }: { call: AnalysisToolCall }) {
  const [expanded, setExpanded] = useState(false)
  const label = TOOL_LABELS[call.tool] ?? call.tool
  const argsPreview = Object.keys(call.args).length > 0
    ? JSON.stringify(call.args, null, 2)
    : null

  return (
    <div className="rounded-md border border-border/60 bg-surface/30">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full cursor-pointer items-center gap-2 px-3 py-2 text-left text-xs transition hover:bg-surface-subtle/40"
      >
        {call.status === 'running' ? (
          <span className="inline-block size-3 animate-spin rounded-full border-[1.5px] border-border-emphasis border-t-emerald-400" />
        ) : (
          <span className="text-sky-300/70">&#9654;</span>
        )}
        <span className="font-medium text-content-strong">{label}</span>
        {call.status === 'running' && (
          <span className="text-content-muted">running...</span>
        )}
        <span
          aria-hidden="true"
          className={`ml-auto inline-flex size-3 shrink-0 items-center justify-center text-content-muted transition-transform duration-150 ${expanded ? 'rotate-90' : ''}`}
        >
          <svg viewBox="0 0 12 12" className="size-3" fill="none">
            <path d="M4 2.5L8 6L4 9.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
        </span>
      </button>

      {expanded && (
        <div className="space-y-2 border-t border-border/40 px-3 py-2">
          {argsPreview && (
            <div>
              <p className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-content-muted">Arguments</p>
              <pre className="max-h-32 overflow-auto whitespace-pre-wrap rounded bg-canvas/60 px-2 py-1.5 text-[11px] leading-relaxed text-content-tertiary">
                {argsPreview}
              </pre>
            </div>
          )}
          {call.result && (
            <div>
              <p className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-content-muted">Result</p>
              <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-canvas/60 px-2 py-1.5 text-[11px] leading-relaxed text-content-tertiary">
                {formatResult(call.result)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function formatResult(raw: string): string {
  try {
    const parsed = JSON.parse(raw)
    return JSON.stringify(parsed, null, 2)
  } catch {
    return raw
  }
}

function ExpandableSection({
  label,
  icon,
  preview,
  tone = 'thinking',
  isLive = false,
  children,
}: {
  label: string
  icon: React.ReactNode
  preview?: string
  tone?: SectionTone
  isLive?: boolean
  children: React.ReactNode
}) {
  const [expanded, setExpanded] = useState(isLive)
  const [prevIsLive, setPrevIsLive] = useState(isLive)
  if (isLive && isLive !== prevIsLive) {
    setPrevIsLive(isLive)
    setExpanded(true)
  } else if (isLive !== prevIsLive) {
    setPrevIsLive(isLive)
  }
  const styles = SECTION_STYLES[tone]

  return (
    <div className={`rounded-md border px-2.5 py-2 ${styles.container}`}>
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className={`mb-1.5 flex w-full cursor-pointer items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider transition ${styles.label}`}
      >
        <span className={styles.icon}>{icon}</span>
        {label}
        <span
          aria-hidden="true"
          className={`inline-flex size-3 items-center justify-center transition-transform duration-150 ${expanded ? 'rotate-90' : ''} ${styles.icon}`}
        >
          <svg viewBox="0 0 12 12" className="size-3" fill="none">
            <path d="M4 2.5L8 6L4 9.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
        </span>
      </button>
      {expanded ? (
        children
      ) : preview ? (
        <p className={`truncate text-xs ${styles.preview}`}>{preview}</p>
      ) : null}
    </div>
  )
}

function StageCard({ stage }: { stage: AnalysisStage }) {
  const isActive = stage.status === 'running'
  const hasDetails = stage.thinking || stage.toolCalls.length > 0 || stage.output
  const [isExpanded, setIsExpanded] = useState(isActive)
  const [prevStatus, setPrevStatus] = useState(stage.status)
  const thinkingContentRef = useRef<HTMLDivElement>(null)
  const displayLabel = STAGE_DISPLAY_LABELS[stage.name] ?? stage.label

  if (stage.status !== prevStatus) {
    const wasRunning = prevStatus === 'running'
    const isNowRunning = stage.status === 'running'
    setPrevStatus(stage.status)
    if (isNowRunning) {
      setIsExpanded(true)
    } else if (wasRunning && !isNowRunning) {
      setIsExpanded(false)
    }
  }

  useEffect(() => {
    if (!isActive || !isExpanded || !stage.thinking) return

    const container = thinkingContentRef.current
    if (!container) return

    container.scrollTop = container.scrollHeight
  }, [isActive, isExpanded, stage.thinking])

  return (
    <div
      className={`animate-fade-in-up rounded-lg border transition-colors duration-300 ${
        isActive
          ? 'border-emerald-500/30 bg-surface/60'
          : stage.status === 'failed'
            ? 'border-rose-500/20 bg-surface/30'
            : 'border-border/50 bg-surface/20'
      }`}
    >
      <button
        type="button"
        onClick={() => setIsExpanded((prev) => !prev)}
        className="flex w-full cursor-pointer items-center gap-3 px-4 py-3 text-left transition hover:bg-surface-subtle/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/60 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
      >
        <StageIcon status={stage.status} />
        <div className="min-w-0 flex-1">
          <span className="text-sm font-medium text-content-strong">{displayLabel}</span>
          <span className="ml-2 text-xs text-content-muted">
            {stage.index + 1} of {stage.total}
          </span>
        </div>
        {stage.status === 'complete' && (
          <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-400">
            Done
          </span>
        )}
        {stage.status === 'failed' && (
          <span className="rounded-full bg-rose-500/10 px-2 py-0.5 text-[10px] font-medium text-rose-400">
            Failed
          </span>
        )}
        {stage.status === 'rewind' && (
          <span className="rounded-full bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-400">
            Gaps Found
          </span>
        )}
        {hasDetails ? (
          <span
            aria-hidden="true"
            className={`inline-flex size-3 shrink-0 items-center justify-center text-content-muted transition-transform duration-150 ${
              isExpanded ? 'rotate-90' : ''
            }`}
          >
            <svg viewBox="0 0 12 12" className="size-3" fill="none">
              <path d="M4 2.5L8 6L4 9.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
          </span>
        ) : null}
      </button>

      {hasDetails && isExpanded && (
        <div className="space-y-2 border-t border-border/40 px-4 py-3">
          {stage.thinking && (
            <ExpandableSection
              label="LLM Thinking"
              preview={stage.thinking.slice(0, 120) + (stage.thinking.length > 120 ? '...' : '')}
              tone="thinking"
              isLive={isActive}
              icon={
                <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
                  <circle cx="6" cy="6" r="2" fill="currentColor" />
                  <circle cx="6" cy="6" r="5" stroke="currentColor" strokeWidth="1" opacity="0.4" />
                </svg>
              }
            >
              <div
                ref={thinkingContentRef}
                className="max-h-64 overflow-x-hidden overflow-y-auto rounded-md border border-border/50 bg-canvas/50 px-3 py-2"
              >
                {isActive ? (
                  <div className="whitespace-pre-wrap break-words [overflow-wrap:anywhere] text-xs leading-relaxed text-content-tertiary">
                    {renderInlineMarkdown(stage.thinking)}
                    <span className="ml-0.5 inline-block h-4 w-0.5 animate-pulse bg-content-tertiary" />
                  </div>
                ) : (
                  <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere] text-xs leading-relaxed text-content-tertiary">
                    {stage.thinking}
                  </p>
                )}
              </div>
            </ExpandableSection>
          )}

          {stage.toolCalls.length > 0 && (
            <div className="space-y-1.5 rounded-md border border-border/60 bg-surface/30 px-2.5 py-2">
              <p className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-sky-300/85">
                <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
                  <path d="M3 4L6 1L9 4M3 8L6 11L9 8" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                Tool Calls ({stage.toolCalls.length})
              </p>
              {stage.toolCalls.map((call, idx) => (
                <ToolCallRow key={`${call.tool}-${idx}`} call={call} />
              ))}
            </div>
          )}

          {stage.output && (
            <ExpandableSection
              label="Stage Output"
              preview={stage.output.split('\n')[0].slice(0, 120)}
              tone="output"
              icon={
                <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
                  <rect x="1.5" y="2" width="9" height="8" rx="1.5" stroke="currentColor" strokeWidth="1" />
                  <path d="M4 5L5.5 6.5L8 4" stroke="currentColor" strokeWidth="1" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              }
            >
              <div className="max-h-64 overflow-auto rounded-md border border-border/50 bg-canvas/50 px-3 py-2">
                <pre className="whitespace-pre-wrap text-xs leading-relaxed text-content-secondary">
                  {stage.output}
                </pre>
              </div>
            </ExpandableSection>
          )}
        </div>
      )}
    </div>
  )
}

function getCurrentPassStages(stages: AnalysisStage[]): AnalysisStage[] {
  if (stages.length === 0) return []

  let lastPassStart = 0
  for (let index = 0; index < stages.length; index += 1) {
    if (stages[index]?.index === 0) {
      lastPassStart = index
    }
  }

  return stages.slice(lastPassStart)
}

function ProgressBar({ stages }: { stages: AnalysisStage[] }) {
  if (stages.length === 0) return null
  const currentPassStages = getCurrentPassStages(stages)
  const total = currentPassStages[0]?.total ?? stages[0]?.total ?? 0
  const completed = currentPassStages.filter((stage) => stage.status === 'complete').length
  const progress = total > 0 ? Math.min(100, (completed / total) * 100) : 0
  const passCount = stages.filter((stage) => stage.index === 0).length
  const hasRefinementCycle = passCount > 1 || stages.some((stage) => stage.status === 'rewind')
  const progressLabel = hasRefinementCycle
    ? `Evidence Pass ${Math.max(passCount, 1)} · ${completed} / ${total} stages`
    : `${completed} / ${total} stages`

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs text-content-muted">
        <span>Analysis Progress</span>
        <span>{progressLabel}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-subtle">
        <div
          className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-emerald-400 transition-all duration-500 ease-out"
          style={{ width: `${progress}%` }}
        />
      </div>
      {hasRefinementCycle ? (
        <p className="text-[11px] text-amber-300/80">
          Conflicts were detected, so the agent is collecting targeted evidence to resolve them.
        </p>
      ) : null}
    </div>
  )
}

interface Props {
  analysisStages?: AnalysisStage[]
  status?: 'running' | 'completed' | 'failed'
  error?: string
}

export function AnalysisProgressView({
  analysisStages: providedAnalysisStages,
  status = 'running',
  error,
}: Props = {}) {
  const storeAnalysisStages = useUiStore((state) => state.analysisStages)
  const analysisStages = providedAnalysisStages ?? storeAnalysisStages
  const bottomRef = useRef<HTMLDivElement>(null)
  const isRunning = status === 'running'

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [analysisStages])

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-5 py-10">
      <div className="flex items-center gap-3">
        {isRunning ? (
          <span className="inline-block size-4 animate-spin rounded-full border-2 border-border-emphasis border-t-emerald-400" />
        ) : status === 'failed' ? (
          <span className="inline-flex size-4 items-center justify-center rounded-full bg-rose-500/20 text-rose-400">
            <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
              <path d="M3 3L9 9M9 3L3 9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
          </span>
        ) : (
          <span className="inline-flex size-4 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-400">
            <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
              <path d="M2.5 6L5 8.5L9.5 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
        )}
        <h2 className="text-sm font-semibold uppercase tracking-[0.12em] text-primary">
          {isRunning
            ? 'Analyzing backtest results...'
            : status === 'failed'
              ? 'Backtest analysis failed'
              : 'Backtest analysis complete'}
        </h2>
      </div>

      <ProgressBar stages={analysisStages} />

      <div className="space-y-3">
        {analysisStages.map((stage, idx) => (
          <StageCard
            key={`${stage.name}-${stage.index}-${idx}`}
            stage={stage}
          />
        ))}
      </div>

      {analysisStages.length === 0 && (
        <div className="flex items-center gap-2 text-sm text-content-muted">
          {isRunning ? (
            <span className="inline-block size-3 animate-spin rounded-full border-[1.5px] border-border-emphasis border-t-emerald-400" />
          ) : null}
          {isRunning ? 'Preparing analysis pipeline...' : 'No analysis stages recorded.'}
        </div>
      )}
      {status === 'failed' && error ? (
        <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
          {error}
        </div>
      ) : null}

      <div ref={bottomRef} />
    </div>
  )
}
