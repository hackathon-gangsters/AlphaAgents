import { useState } from 'react'
import type { ReactNode } from 'react'
import type { BacktestPayload, StrategyPlanPayload } from '@/types/artifact'
import { runStrategy } from '@/api/contracts'
import { useUiStore } from '@/store/uiStore'

interface Props {
  artifactId: string
  payload: StrategyPlanPayload
}

const formatFeeBps = (feePct: number): string => `${(feePct * 10000).toFixed(0)} bps`

const formatFillTiming = (value: string): string =>
  value
    .split('_')
    .map((word) => (word ? `${word[0].toUpperCase()}${word.slice(1)}` : word))
    .join(' ')

const RUN_BACKTEST_CHAT_PROMPT = 'Run a backtest on this strategy plan.'
const RUN_BACKTEST_SYSTEM_MESSAGE = 'Running the backtest now. I will share the results when it completes.'
const RUN_BACKTEST_COMPLETE_MESSAGE = 'Backtest complete. How would you want to proceed?'

interface ConfigItem {
  label: string
  value: string
}

const CODE_KEYWORDS = new Set([
  'and', 'as', 'async', 'await', 'break', 'case', 'catch', 'class', 'const', 'continue',
  'def', 'del', 'elif', 'else', 'except', 'export', 'False', 'finally', 'for', 'from',
  'function', 'if', 'import', 'in', 'is', 'let', 'match', 'new', 'None', 'not', 'null',
  'or', 'pass', 'raise', 'return', 'switch', 'throw', 'True', 'try', 'var', 'while', 'with', 'yield',
])

function renderHighlightedCode(code: string): ReactNode[] {
  const tokenPattern = /(#[^\n]*|\/\/[^\n]*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_]\w*\b)/g
  const lines = code.split('\n')

  return lines.flatMap((line, lineIndex) => {
    const tokens: ReactNode[] = []
    let cursor = 0

    for (const match of line.matchAll(tokenPattern)) {
      const fullMatch = match[0]
      const start = match.index ?? 0

      if (start > cursor) {
        const plain = line.slice(cursor, start)
        tokens.push(<span key={`plain-${lineIndex}-${cursor}`}>{plain}</span>)
      }

      const className = fullMatch.startsWith('#') || fullMatch.startsWith('//')
        ? 'text-content-muted'
        : fullMatch.startsWith('"') || fullMatch.startsWith('\'')
          ? 'text-emerald-300'
          : /^\d/.test(fullMatch)
            ? 'text-amber-300'
            : CODE_KEYWORDS.has(fullMatch)
              ? 'text-sky-300'
              : 'text-content-secondary'

      tokens.push(
        <span key={`tok-${lineIndex}-${start}`} className={className}>
          {fullMatch}
        </span>,
      )
      cursor = start + fullMatch.length
    }

    if (cursor < line.length) {
      tokens.push(<span key={`tail-${lineIndex}-${cursor}`}>{line.slice(cursor)}</span>)
    }

    if (lineIndex < lines.length - 1) tokens.push('\n')
    return tokens
  })
}

export function StrategyPlanView({ artifactId, payload }: Props) {
  const [error, setError] = useState<string | null>(null)
  const [isSymbolsOpen, setIsSymbolsOpen] = useState(false)
  const addArtifact = useUiStore((state) => state.addArtifact)
  const addChatMessage = useUiStore((state) => state.addChatMessage)
  const markStrategyBacktestCompleted = useUiStore((state) => state.markStrategyBacktestCompleted)
  const setStrategyBacktestRunning = useUiStore((state) => state.setStrategyBacktestRunning)
  const isRunning = useUiStore((state) => state.runningBacktestStrategyArtifactIds.includes(artifactId))
  const hasCompletedBacktestRun = useUiStore((state) =>
    state.completedBacktestStrategyArtifactIds.includes(artifactId),
  )

  const { config, generatedCode, preview } = payload
  const configItems: ConfigItem[] = [
    { label: 'Universe', value: `${config.symbolCount} stocks` },
    { label: 'Date range', value: `${config.startDate} - ${config.endDate}` },
    { label: 'Max positions', value: String(config.maxPositions) },
    { label: 'Fill timing', value: formatFillTiming(config.fillTiming) },
    { label: 'Trading fee', value: formatFeeBps(config.tradingFeePct) },
  ]
  const configLastRowStartIndex =
    configItems.length % 2 === 0 ? configItems.length - 2 : configItems.length - 1

  const handleRunBacktest = async () => {
    if (isRunning || hasCompletedBacktestRun) return

    addChatMessage('user', RUN_BACKTEST_CHAT_PROMPT)
    addChatMessage('assistant', RUN_BACKTEST_SYSTEM_MESSAGE)
    setStrategyBacktestRunning(artifactId, true)
    setError(null)
    try {
      const artifact = await runStrategy(payload)
      addArtifact(artifact)
      if (artifact.type === 'backtest') {
        const backtestPayload = artifact.payload as BacktestPayload
        addChatMessage('assistant', RUN_BACKTEST_COMPLETE_MESSAGE, {
          type: 'backtest_actions',
          runId: artifact.id,
          strategyConfig: backtestPayload.strategyConfig,
        })
      } else {
        addChatMessage('assistant', RUN_BACKTEST_COMPLETE_MESSAGE)
      }
      markStrategyBacktestCompleted(artifactId)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Backtest failed')
    } finally {
      setStrategyBacktestRunning(artifactId, false)
    }
  }

  return (
    <div className="space-y-10">
      <div className="flex items-start justify-between gap-4">
        <div>
          <span className="inline-flex items-center rounded-full border border-emerald-500/30 bg-emerald-500/15 px-3 py-1 text-xs font-medium text-emerald-200">
            {preview}
          </span>
        </div>
        <button
          type="button"
          onClick={handleRunBacktest}
          disabled={isRunning || hasCompletedBacktestRun}
          className={`shrink-0 rounded-lg border px-5 py-2 text-sm font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${
            hasCompletedBacktestRun
              ? 'border-border-strong bg-border-strong text-content-secondary'
              : 'border-primary bg-primary text-white hover:border-primary-hover hover:bg-primary-hover'
          }`}
        >
          {isRunning ? 'Running...' : hasCompletedBacktestRun ? 'Backtest Complete' : 'Run Backtest'}
        </button>
      </div>

      {error ? (
        <p className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
          {error}
        </p>
      ) : null}

      <div>
        <h3 className="mb-3 text-sm font-semibold text-content">Strategy Config</h3>
        <div className="rounded-lg border border-border-strong bg-surface/80 p-4">
          <div className="grid grid-cols-1 gap-x-6 md:grid-cols-2">
            {configItems.map((item, index) => (
              <div
                key={item.label}
                className={`flex items-center gap-3 border-b border-border/70 py-2.5 last:border-b-0 ${
                  index >= configLastRowStartIndex ? 'md:border-b-0' : ''
                }`}
              >
                <p className="w-28 shrink-0 text-xs uppercase tracking-wide text-content-muted">{item.label}</p>
                {item.label === 'Universe' ? (
                  <div className="flex items-center gap-3">
                    <p className="text-sm font-medium text-content">{item.value}</p>
                    <div className="relative">
                      <button
                        type="button"
                        onClick={() => setIsSymbolsOpen((current) => !current)}
                        aria-expanded={isSymbolsOpen}
                        aria-controls="universe-symbols-popover"
                        className="w-14 rounded-lg border border-border-strong px-2 py-1 text-xs font-medium text-content-secondary transition hover:border-border-emphasis hover:text-content"
                      >
                        {isSymbolsOpen ? 'Hide' : 'Show'}
                      </button>
                      {isSymbolsOpen ? (
                        <div
                          id="universe-symbols-popover"
                          className="absolute bottom-full left-0 z-20 mb-2 w-max max-w-[17.5rem] rounded-lg border border-border-strong bg-surface/95 shadow-lg"
                        >
                          <div className="max-h-40 overflow-y-auto px-3 py-2">
                            <div className="flex flex-wrap gap-2">
                              {config.universe.map((symbol) => (
                                <span
                                  key={symbol}
                                  className="rounded-md border border-border-strong bg-surface-subtle/80 px-2 py-1 text-xs font-medium text-content-strong"
                                >
                                  {symbol}
                                </span>
                              ))}
                            </div>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  </div>
                ) : (
                  <p className="text-sm font-medium text-content">{item.value}</p>
                )}
              </div>
            ))}
          </div>
          <div className="mt-4 space-y-3 border-t border-border/70 pt-4">
            <div className="space-y-1.5">
              <p className="text-xs uppercase tracking-wide text-content-muted">Entry rule</p>
              <p className="text-sm leading-relaxed text-content-strong">{config.entryRule}</p>
            </div>
            <div className="space-y-1.5">
              <p className="text-xs uppercase tracking-wide text-content-muted">Exit rule</p>
              <p className="text-sm leading-relaxed text-content-strong">{config.exitRule}</p>
            </div>
          </div>
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-content">Generated Signal Code</h3>
        <pre className="overflow-x-auto rounded-lg border border-border-strong bg-surface/80 p-4 text-xs leading-relaxed text-content-secondary">
          <code>{renderHighlightedCode(generatedCode)}</code>
        </pre>
      </div>

    </div>
  )
}
