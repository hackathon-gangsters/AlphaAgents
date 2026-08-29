import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent, ReactNode } from 'react'
import { runStrategy } from '@/api/contracts'
import { Button } from '@/components/ui'
import { usePromptSubmission } from '@/hooks/usePromptSubmission'
import { useUiStore } from '@/store/uiStore'
import type { BacktestPayload, StrategyPlanPayload } from '@/types/artifact'
import { parseMessageBlocks, renderInlineMarkdown } from '@/utils/renderMarkdown'

const CODE_KEYWORDS = new Set([
  'and', 'as', 'async', 'await', 'break', 'case', 'catch', 'class', 'const', 'continue',
  'def', 'del', 'elif', 'else', 'except', 'export', 'False', 'finally', 'for', 'from',
  'function', 'if', 'import', 'in', 'is', 'let', 'match', 'new', 'None', 'not', 'null',
  'or', 'pass', 'raise', 'return', 'switch', 'throw', 'True', 'try', 'var', 'while', 'with', 'yield',
])

const RUN_BACKTEST_CHAT_PROMPT = 'Run a backtest on this strategy plan.'
const RUN_BACKTEST_SYSTEM_MESSAGE = 'Running the backtest now. I will share the results when it completes.'
const RUN_BACKTEST_COMPLETE_MESSAGE = 'Backtest complete. How would you want to proceed?'
const BACKTEST_FOLLOW_UP_ACTIONS = [
  { label: 'Full Analysis', prompt: 'Run a full post-backtest analysis on these results' },
  { label: 'Validate Strategy', prompt: 'Is this strategy real or overfit? Validate the backtest results' },
  { label: 'Explain Drawdowns', prompt: 'Explain the major drawdowns in this backtest' },
  { label: 'Cost Sensitivity', prompt: 'How sensitive are these results to transaction costs?' },
]
const getLastAssistantMessageIndex = (messages: Array<{ role: 'user' | 'assistant' }>): number | null => {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    if (messages[index]?.role === 'assistant') return index
  }
  return null
}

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

function renderAssistantMessage(text: string): ReactNode {
  const blocks = parseMessageBlocks(text)

  return blocks.map((block, blockIndex) => {
    if (block.type === 'list') {
      return (
        <ul key={`list-${blockIndex}`} className="list-disc space-y-1 pl-5">
          {block.items.map((item, itemIndex) => (
            <li key={`item-${blockIndex}-${itemIndex}`}>{renderInlineMarkdown(item)}</li>
          ))}
        </ul>
      )
    }

    if (block.type === 'heading') {
      const Tag = `h${Math.min(block.level, 4)}` as 'h1' | 'h2' | 'h3' | 'h4'
      const sizes: Record<string, string> = {
        h1: 'text-base font-bold',
        h2: 'text-sm font-semibold',
        h3: 'text-sm font-semibold',
        h4: 'text-sm font-medium',
      }
      return (
        <Tag key={`heading-${blockIndex}`} className={`${sizes[Tag]} mt-3 mb-1 text-content`}>
          {renderInlineMarkdown(block.text)}
        </Tag>
      )
    }

    if (block.type === 'code') {
      return (
        <div key={`code-${blockIndex}`} className="space-y-1">
          {block.language ? (
            <p className="text-[10px] uppercase tracking-[0.12em] text-content-muted/90">{block.language}</p>
          ) : null}
          <pre className="overflow-x-auto rounded-lg border border-border bg-canvas px-3 py-2.5 text-[12.5px] leading-relaxed text-content-secondary">
            <code className="font-mono">{renderHighlightedCode(block.code)}</code>
          </pre>
        </div>
      )
    }

    return (
      <p key={`paragraph-${blockIndex}`} className="whitespace-pre-wrap leading-relaxed">
        {renderInlineMarkdown(block.lines.join('\n'))}
      </p>
    )
  })
}

export function RightPanel() {
  const [prompt, setPrompt] = useState('')
  const [runBacktestAnchorIndex, setRunBacktestAnchorIndex] = useState<number | null>(null)
  const [chatBacktestPlan, setChatBacktestPlan] = useState<{
    artifactId: string
    payload: StrategyPlanPayload
  } | null>(null)
  const { isBusy, submitPrompt } = usePromptSubmission()
  const scrollRef = useRef<HTMLDivElement>(null)

  const chat = useUiStore((state) => state.chat)
  const activeArtifact = useUiStore((state) =>
    state.artifacts.find((artifact) => artifact.id === state.activeArtifactId),
  )
  const addArtifact = useUiStore((state) => state.addArtifact)
  const addChatMessage = useUiStore((state) => state.addChatMessage)
  const markStrategyBacktestCompleted = useUiStore((state) => state.markStrategyBacktestCompleted)
  const setStrategyBacktestRunning = useUiStore((state) => state.setStrategyBacktestRunning)
  const isRunningBacktest = useUiStore((state) =>
    chatBacktestPlan ? state.runningBacktestStrategyArtifactIds.includes(chatBacktestPlan.artifactId) : false,
  )
  const hasCompletedBacktestRun = useUiStore((state) =>
    chatBacktestPlan ? state.completedBacktestStrategyArtifactIds.includes(chatBacktestPlan.artifactId) : false,
  )

  const promptPlaceholder = chat.length > 0 ? 'Reply...' : 'How can I help you today?'

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [chat.length, isBusy])

  useEffect(() => {
    if (!activeArtifact || activeArtifact.type !== 'strategy_plan') return
    if (chatBacktestPlan?.artifactId === activeArtifact.id) return

    setChatBacktestPlan({
      artifactId: activeArtifact.id,
      payload: activeArtifact.payload as StrategyPlanPayload,
    })
    setRunBacktestAnchorIndex(getLastAssistantMessageIndex(chat))
  }, [activeArtifact, chat, chatBacktestPlan?.artifactId])

  useEffect(() => {
    if (!chatBacktestPlan || runBacktestAnchorIndex !== null) return
    setRunBacktestAnchorIndex(getLastAssistantMessageIndex(chat))
  }, [chat, chatBacktestPlan, runBacktestAnchorIndex])

  const onPromptSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const didSubmit = await submitPrompt(prompt)
    if (didSubmit) setPrompt('')
  }

  const onPromptKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== 'Enter' || event.shiftKey) return
    event.preventDefault()
    event.currentTarget.form?.requestSubmit()
  }

  const onRunBacktestFromChat = async () => {
    if (!chatBacktestPlan || isRunningBacktest || hasCompletedBacktestRun) return

    setStrategyBacktestRunning(chatBacktestPlan.artifactId, true)
    addChatMessage('user', RUN_BACKTEST_CHAT_PROMPT)
    addChatMessage('assistant', RUN_BACKTEST_SYSTEM_MESSAGE)

    try {
      const artifact = await runStrategy(chatBacktestPlan.payload)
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
      markStrategyBacktestCompleted(chatBacktestPlan.artifactId)
    } catch (error) {
      addChatMessage('assistant', `Backtest failed: ${(error as Error).message}`)
    } finally {
      setStrategyBacktestRunning(chatBacktestPlan.artifactId, false)
    }
  }

  return (
    <aside className="flex h-full min-h-0 flex-col border-l border-border bg-surface">
      <div className="border-b border-border px-5 py-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-primary">Research assistant</p>
        <p className="mt-1 text-sm text-content-muted">Ask questions or continue the workflow.</p>
      </div>
      <div ref={scrollRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto p-5">
        {chat.map((message, index) => (
          <div key={message.id} className="space-y-2">
            {message.role === 'user' ? (
              <div className="ml-auto w-fit max-w-[92%] rounded-xl border border-primary-border bg-primary-soft px-3 py-2 text-sm text-content">
                <p className="whitespace-pre-wrap leading-relaxed">{message.text}</p>
              </div>
            ) : (
              <div className="w-full space-y-2 px-1 py-1 text-sm text-content-secondary">
                {renderAssistantMessage(message.text)}
              </div>
            )}
            {message.role === 'assistant' && message.actionCard?.type === 'backtest_actions' ? (
              <div className="flex flex-wrap gap-2 px-1 pt-1">
                {BACKTEST_FOLLOW_UP_ACTIONS.map((action) => (
                  <Button
                    key={action.label}
                    disabled={isBusy}
                    onClick={() => { void submitPrompt(action.prompt) }}
                    className="whitespace-nowrap"
                  >
                    {action.label}
                  </Button>
                ))}
              </div>
            ) : null}
            {chatBacktestPlan && runBacktestAnchorIndex === index ? (
              <div className="px-1 py-1">
                <Button
                  onClick={onRunBacktestFromChat}
                  disabled={isRunningBacktest || hasCompletedBacktestRun}
                  variant={hasCompletedBacktestRun ? 'secondary' : 'primary'}
                  className="w-44 shrink-0"
                >
                  {isRunningBacktest ? 'Running...' : hasCompletedBacktestRun ? 'Backtest Complete' : 'Run Backtest'}
                </Button>
              </div>
            ) : null}
          </div>
        ))}
        {chatBacktestPlan && runBacktestAnchorIndex === null ? (
          <div className="px-1 py-1">
            <Button
              onClick={onRunBacktestFromChat}
              disabled={isRunningBacktest || hasCompletedBacktestRun}
              variant={hasCompletedBacktestRun ? 'secondary' : 'primary'}
              className="w-44 shrink-0"
            >
              {isRunningBacktest ? 'Running...' : hasCompletedBacktestRun ? 'Backtest Complete' : 'Run Backtest'}
            </Button>
          </div>
        ) : null}

        {isBusy && (
          <div className="flex items-center gap-2 px-1 py-2 text-xs text-content-muted">
            <span className="inline-block size-3 animate-spin rounded-full border-2 border-content-muted border-t-content-strong" />
            <span>Thinking...</span>
          </div>
        )}
      </div>

      <form onSubmit={onPromptSubmit} className="border-t border-border bg-surface px-4 py-3">
        <div className="rounded-xl border border-border-strong bg-surface p-2 shadow-sm focus-within:border-primary focus-within:ring-2 focus-within:ring-primary-border">
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            onKeyDown={onPromptKeyDown}
            rows={2}
            placeholder={promptPlaceholder}
            className="min-h-10 w-full resize-none bg-transparent p-1.5 text-sm text-content placeholder:text-content-muted focus:outline-none"
          />
          <div className="mt-1 flex justify-end px-1 pb-1">
            <Button
              type="submit"
              disabled={isBusy}
              aria-label="Submit request"
              size="icon"
            >
              ^
            </Button>
          </div>
        </div>
      </form>
    </aside>
  )
}
