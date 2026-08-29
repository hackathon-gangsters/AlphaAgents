import { useEffect, useRef, useState } from 'react'
import { useUiStore } from '@/store/uiStore'
import type { ValidationTimelineEntry } from '@/types/artifact'

const TOOL_LABELS: Record<string, string> = {
  get_available_filters: 'Discovering filters',
  get_symbols: 'Resolving symbols',
  get_price_summary: 'Fetching price data',
  plan_strategy: 'Planning strategy',
  run_backtest: 'Running backtest',
  get_schema: 'Inspecting analysis store',
  execute_python_code: 'Running analysis code',
  plot: 'Creating visualization',
}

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

interface Props {
  streamingText?: string
  streamingTimeline?: ValidationTimelineEntry[]
  streamingToolStatus?: { tool: string; status: 'running' | 'done' } | null
  status?: 'running' | 'completed' | 'failed'
  error?: string
}

const PREVIEW_LINE_LIMIT = 5

const getLinePreview = (
  content: string,
  lineLimit: number,
): { visibleText: string; hiddenLineCount: number } => {
  const lines = content.split('\n')
  if (lines.length <= lineLimit) {
    return { visibleText: content, hiddenLineCount: 0 }
  }

  return {
    visibleText: lines.slice(0, lineLimit).join('\n'),
    hiddenLineCount: lines.length - lineLimit,
  }
}

export function StreamingProgressView({
  streamingText: providedStreamingText,
  streamingTimeline: providedStreamingTimeline,
  streamingToolStatus: providedStreamingToolStatus,
  status = 'running',
  error,
}: Props = {}) {
  const [expandedEntryIndices, setExpandedEntryIndices] = useState<number[]>([])
  const [isLiveEntryExpanded, setIsLiveEntryExpanded] = useState(true)
  const liveContentRef = useRef<HTMLDivElement>(null)
  const storeStreamingText = useUiStore((state) => state.streamingText)
  const storeStreamingTimeline = useUiStore((state) => state.streamingTimeline)
  const storeStreamingToolStatus = useUiStore((state) => state.streamingToolStatus)
  const streamingText = providedStreamingText ?? storeStreamingText
  const streamingTimeline = providedStreamingTimeline ?? storeStreamingTimeline
  const streamingToolStatus = providedStreamingToolStatus ?? storeStreamingToolStatus
  const hasTimelineContent = streamingTimeline.length > 0 || streamingToolStatus || streamingText
  const isRunning = status === 'running'
  const isToolRunning = isRunning && streamingToolStatus?.status === 'running'
  const liveStreamLabel = isToolRunning && streamingToolStatus
    ? (TOOL_LABELS[streamingToolStatus.tool] ?? `Running ${streamingToolStatus.tool}`)
    : (streamingTimeline[streamingTimeline.length - 1]?.label ?? 'Live output')
  const hasLiveStreamText = streamingText.trim().length > 0
  const timelineEntries = [
    ...streamingTimeline.map((entry) => ({ ...entry, isLive: false })),
    ...(hasLiveStreamText && isRunning
      ? [{ label: liveStreamLabel, content: streamingText, isLive: true }]
      : []),
  ]

  useEffect(() => {
    if (!isRunning || !hasLiveStreamText || !isLiveEntryExpanded) return

    const container = liveContentRef.current
    if (!container) return

    container.scrollTop = container.scrollHeight
  }, [hasLiveStreamText, isLiveEntryExpanded, isRunning, streamingText])

  const toggleEntry = (index: number) => {
    setExpandedEntryIndices((current) =>
      current.includes(index) ? current.filter((item) => item !== index) : [...current, index],
    )
  }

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
          {isRunning ? 'Alpha Agents is working...' : status === 'failed' ? 'Alpha Agents process failed' : 'Alpha Agents process completed'}
        </h2>
      </div>

      {hasTimelineContent && (
        <div className="space-y-3">
          {timelineEntries.map((entry, i) => {
            const isExpanded = entry.isLive ? isLiveEntryExpanded : expandedEntryIndices.includes(i)
            const { visibleText, hiddenLineCount } = entry.content
              ? getLinePreview(entry.content, PREVIEW_LINE_LIMIT)
              : { visibleText: '', hiddenLineCount: 0 }
            const showCollapsedHint = !isExpanded && hiddenLineCount > 0
            const toggleCurrentEntry = () => {
              if (entry.isLive) {
                setIsLiveEntryExpanded((current) => !current)
                return
              }
              toggleEntry(i)
            }

            return (
              <div
                key={`tl-${i}-${entry.label}`}
                className={`animate-fade-in-up rounded text-sm transition-all duration-300 ${
                  entry.isLive && isRunning
                    ? 'rounded-lg border border-emerald-500/30 bg-surface/60 px-3 py-2.5'
                    : 'rounded-lg border border-border/50 bg-surface/20 px-3 py-2.5'
                }`}
              >
                <button
                  type="button"
                  onClick={toggleCurrentEntry}
                  className="inline-flex w-full cursor-pointer items-center gap-2 rounded px-1 py-0.5 text-left transition hover:text-content focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/60 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
                >
                  {entry.isLive && isRunning ? (
                    <span className="inline-block size-4 animate-spin rounded-full border-2 border-border-emphasis border-t-emerald-400" />
                  ) : (
                    <span className="inline-flex size-4 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-400">
                      <svg viewBox="0 0 12 12" className="size-2.5" fill="none">
                        <path d="M2.5 6L5 8.5L9.5 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    </span>
                  )}
                  <span className="font-medium text-content-secondary">{entry.label}</span>
                  <span
                    aria-hidden="true"
                    className={`inline-flex size-3 shrink-0 items-center justify-center text-content-muted transition-all duration-150 ${
                      isExpanded ? 'rotate-90 opacity-100' : 'rotate-0 opacity-100'
                    }`}
                  >
                    <svg viewBox="0 0 12 12" className="size-3" fill="none">
                      <path d="M4 2.5L8 6L4 9.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                    </svg>
                  </span>
                </button>

                {entry.content ? (
                  <>
                    <div className="mt-1.5 w-full rounded-lg border border-border bg-surface/60 px-3 py-2 text-left">
                      {isExpanded ? (
                        <div
                          ref={entry.isLive ? liveContentRef : undefined}
                          className="max-h-64 overflow-x-hidden overflow-y-auto"
                        >
                          {entry.isLive ? (
                            <div className="whitespace-pre-wrap break-words [overflow-wrap:anywhere] text-xs leading-relaxed text-content-tertiary">
                              {renderInlineMarkdown(entry.content)}
                              <span className="ml-0.5 inline-block h-4 w-0.5 animate-pulse bg-content-tertiary" />
                            </div>
                          ) : (
                            <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere] text-xs leading-relaxed text-content-tertiary">
                              {entry.content}
                            </p>
                          )}
                        </div>
                      ) : (
                        <p
                          className="max-h-[6.25rem] overflow-hidden whitespace-pre-wrap break-words [overflow-wrap:anywhere] text-xs leading-relaxed text-content-tertiary"
                        >
                          {visibleText}
                        </p>
                      )}
                    </div>
                    {showCollapsedHint ? (
                      <p className="mt-1 text-[11px] font-medium text-content-muted">
                        {hiddenLineCount} more line{hiddenLineCount > 1 ? 's' : ''}. Click title to expand.
                      </p>
                    ) : null}
                  </>
                ) : null}
              </div>
            )
          })}
        </div>
      )}
      {status === 'failed' && error ? (
        <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
          {error}
        </div>
      ) : null}
    </div>
  )
}
