import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import type { NewsItem, RuntimeJob, SymbolHit, WatchEntry } from '@/api/runtimeTypes'
import { searchSymbols } from '@/api/watchlistClient'
import { Badge, Button, Card, TextArea } from '@/components/ui'
import { useTickerNews } from '@/hooks/useTickerNews'
import { useWatchlist } from '@/hooks/useWatchlist'
import { ResearchHeader } from './ResearchHeader'
import { RunSelector } from './RunSelector'
import { changeToneClass, formatChange, formatPrice, timeAgo } from './tickerFormat'

interface TickerDashboardProps {
  jobs: RuntimeJob[]
  isSubmitting: boolean
  error: string | null
  onSubmit: (question: string) => Promise<void>
  onSelectRun: (jobId: string) => void
}

type HomepageView = 'research' | 'watchlist'

function selectedView(searchParams: URLSearchParams): HomepageView {
  return searchParams.get('view') === 'watchlist' ? 'watchlist' : 'research'
}

export function TickerDashboard({
  jobs,
  isSubmitting,
  error,
  onSubmit,
  onSelectRun,
}: TickerDashboardProps) {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const view = selectedView(searchParams)

  const setView = (nextView: HomepageView) => {
    const nextParams = new URLSearchParams(searchParams)
    if (nextView === 'watchlist') {
      nextParams.set('view', 'watchlist')
    } else {
      nextParams.delete('view')
    }
    setSearchParams(nextParams)
  }

  return (
    <main className="flex h-screen flex-col overflow-hidden bg-canvas text-content">
      <ResearchHeader
        onHome={() => navigate('/')}
        actions={<RunSelector jobs={jobs} onSelect={onSelectRun} align="right" showEmptyTrigger />}
      />
      <div className="flex min-h-0 flex-1 flex-col">
        <HomepageModeSwitch view={view} onChange={setView} />
        {view === 'research' ? (
          <ResearchStart isSubmitting={isSubmitting} error={error} onSubmit={onSubmit} />
        ) : (
          <WatchlistHome onOpenTicker={(symbol) => navigate(`/tickers/${symbol}`)} />
        )}
      </div>
    </main>
  )
}

function HomepageModeSwitch({ view, onChange }: { view: HomepageView; onChange: (view: HomepageView) => void }) {
  return (
    <nav className="shrink-0 px-6 pt-6" aria-label="Homepage view">
      <div className="mx-auto flex w-fit rounded-xl border border-border bg-surface-subtle p-1 shadow-card">
        {(['research', 'watchlist'] as const).map((item) => {
          const isSelected = view === item
          return (
            <button
              key={item}
              type="button"
              aria-pressed={isSelected}
              onClick={() => onChange(item)}
              className={`rounded-lg px-4 py-2 text-sm font-semibold transition ${
                isSelected
                  ? 'bg-surface text-primary shadow-card'
                  : 'text-content-muted hover:text-content'
              }`}
            >
              {item === 'research' ? 'Research' : 'Watchlist'}
            </button>
          )
        })}
      </div>
    </nav>
  )
}

function ResearchStart({ isSubmitting, error, onSubmit }: Pick<TickerDashboardProps, 'isSubmitting' | 'error' | 'onSubmit'>) {
  return (
    <section className="flex flex-1 items-center justify-center overflow-y-auto px-6 pb-14 pt-8">
      <div className="w-full max-w-3xl text-center">
        <h1 className="text-4xl font-semibold tracking-tight text-content sm:text-5xl">Alpha Agents</h1>
        <p className="mx-auto mt-4 max-w-xl text-sm leading-relaxed text-content-muted sm:text-base">
          Ask an equity research question and follow it through Analyst, Research, and Validation.
        </p>
        <ResearchComposer isSubmitting={isSubmitting} error={error} onSubmit={onSubmit} />
      </div>
    </section>
  )
}

function ResearchComposer({ isSubmitting, error, onSubmit }: Pick<TickerDashboardProps, 'isSubmitting' | 'error' | 'onSubmit'>) {
  const [question, setQuestion] = useState('')

  const submit = async (event?: FormEvent) => {
    event?.preventDefault()
    const value = question.trim()
    if (!value || isSubmitting) return
    await onSubmit(value)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== 'Enter' || event.shiftKey) return
    event.preventDefault()
    void submit()
  }

  return (
    <form onSubmit={submit} className="mx-auto mt-8 max-w-2xl text-left">
      <div className="rounded-2xl border border-border-strong bg-surface p-3 shadow-card focus-within:border-primary focus-within:ring-2 focus-within:ring-primary-border">
        <TextArea
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={onKeyDown}
          rows={2}
          placeholder="Ask a research question to start an analyst run..."
          className="w-full border-0 bg-transparent px-2 py-1 text-base shadow-none focus:border-transparent focus:ring-0"
        />
        <div className="mt-2 flex items-center justify-between px-1 pb-1">
          <span className="text-xs text-content-muted">Enter to run · Shift+Enter for a new line</span>
          <Button type="submit" disabled={isSubmitting || !question.trim()}>
            {isSubmitting ? 'Starting...' : 'Start research'}
          </Button>
        </div>
      </div>
      {error ? <p className="mt-2 text-sm text-danger">{error}</p> : null}
      <div className="mt-5 flex flex-wrap justify-center gap-2.5">
        {SUGGESTIONS.map((suggestion, index) => (
          <button
            key={suggestion}
            type="button"
            onClick={() => setQuestion(suggestion)}
            className="max-w-sm rounded-xl border border-border-strong bg-surface px-4 py-2.5 text-left text-sm text-content-secondary transition hover:border-primary-border hover:bg-primary-soft hover:text-primary"
          >
            <span className="mr-2 text-xs font-semibold text-content-muted">0{index + 1}</span>
            {suggestion}
          </button>
        ))}
      </div>
    </form>
  )
}

const SUGGESTIONS = [
  "Is NVDA's AI-driven growth durable enough to support a momentum strategy over the next market cycle?",
  'What are the largest fundamental and market risks facing AAPL over the next twelve months?',
]

function WatchlistHome({ onOpenTicker }: { onOpenTicker: (symbol: string) => void }) {
  const { watchlist, addTicker, removeTicker, isLoading, error, isAdding, addError } = useWatchlist()
  const symbols = watchlist.map((entry) => entry.symbol)
  const { news } = useTickerNews(symbols)

  return (
    <div className="flex-1 overflow-y-auto px-6 py-8">
      <div className="mx-auto w-full max-w-6xl">
        <header className="mb-6">
          <h1 className="text-2xl font-semibold tracking-tight">Watchlist</h1>
          <p className="mt-1 text-sm text-content-muted">
            Track tickers by price. When one moves past its threshold, the analyst team runs
            automatically and its report appears here.
          </p>
        </header>

        {error ? <p role="alert" className="mb-4 text-sm text-danger">Unable to load your watchlist: {error}</p> : null}

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
          <section>
            <AddTickerForm onAdd={addTicker} isAdding={isAdding} error={addError} />
            <TickerGrid
              watchlist={watchlist}
              isLoading={isLoading}
              loadError={error}
              onOpen={onOpenTicker}
              onRemove={removeTicker}
            />
          </section>
          <NewsCorner news={news} hasTickers={symbols.length > 0} />
        </div>
      </div>
    </div>
  )
}

interface AddTickerFormProps {
  onAdd: (symbol: string, thresholdPct: number) => Promise<unknown>
  isAdding: boolean
  error: string | null
}

function AddTickerForm({ onAdd, isAdding, error }: AddTickerFormProps) {
  const [query, setQuery] = useState('')
  const [threshold, setThreshold] = useState('3')
  const [hits, setHits] = useState<SymbolHit[]>([])
  const [isOpen, setIsOpen] = useState(false)
  const boxRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const trimmed = query.trim()
    let cancelled = false
    const handle = window.setTimeout(async () => {
      if (!trimmed) {
        if (!cancelled) {
          setHits([])
          setIsOpen(false)
        }
        return
      }
      try {
        const results = await searchSymbols(trimmed, 8)
        if (!cancelled) {
          setHits(results)
          setIsOpen(true)
        }
      } catch {
        if (!cancelled) setHits([])
      }
    }, 180)
    return () => {
      cancelled = true
      window.clearTimeout(handle)
    }
  }, [query])

  useEffect(() => {
    const onPointerDown = (event: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(event.target as Node)) setIsOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    return () => document.removeEventListener('mousedown', onPointerDown)
  }, [])

  const commit = async (symbol: string) => {
    const parsed = Number(threshold)
    const thresholdPct = Number.isFinite(parsed) && parsed > 0 ? parsed : 3
    await onAdd(symbol, thresholdPct)
    setQuery('')
    setHits([])
    setIsOpen(false)
  }

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const chosen = hits[0]?.symbol ?? query.trim().toUpperCase()
    if (!chosen || isAdding) return
    await commit(chosen)
  }

  return (
    <div ref={boxRef} className="relative mb-4">
      <form onSubmit={onSubmit} className="flex items-stretch gap-2">
        <div className="relative flex-1">
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onFocusCapture={() => hits.length > 0 && setIsOpen(true)}
            placeholder="Search a ticker (e.g. NVDA, Apple)"
            className="h-10 w-full rounded-lg border border-border-strong bg-surface px-3 text-sm text-content placeholder:text-content-muted focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary-border"
          />
          {isOpen && hits.length > 0 ? (
            <div className="absolute z-30 mt-1 w-full overflow-hidden rounded-lg border border-border-strong bg-surface shadow-popover">
              {hits.map((hit) => (
                <button
                  key={hit.symbol}
                  type="button"
                  onClick={() => void commit(hit.symbol)}
                  className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition hover:bg-primary-soft"
                >
                  <span className="font-semibold text-content">{hit.symbol}</span>
                  <span className="truncate text-xs text-content-muted">{hit.name}</span>
                </button>
              ))}
            </div>
          ) : null}
        </div>
        <label className="flex items-center gap-1.5 rounded-lg border border-border-strong bg-surface px-2.5">
          <span className="text-xs font-medium text-content-muted">Threshold</span>
          <input
            value={threshold}
            onChange={(event) => setThreshold(event.target.value)}
            inputMode="decimal"
            aria-label="Price move threshold percent"
            title="Price move that triggers an analyst run"
            className="w-10 bg-transparent text-right text-sm text-content focus:outline-none"
          />
          <span className="text-sm text-content-muted">%</span>
        </label>
        <Button type="submit" disabled={isAdding || !query.trim()}>
          {isAdding ? 'Adding...' : 'Add'}
        </Button>
      </form>
      {error ? <p className="mt-2 text-sm text-danger">{error}</p> : null}
    </div>
  )
}

interface TickerGridProps {
  watchlist: WatchEntry[]
  isLoading: boolean
  loadError: string | null
  onOpen: (symbol: string) => void
  onRemove: (symbol: string) => Promise<unknown>
}

function TickerGrid({ watchlist, isLoading, loadError, onOpen, onRemove }: TickerGridProps) {
  if (isLoading) {
    return <Card tone="subtle" className="p-8 text-center text-sm text-content-muted">Loading watchlist…</Card>
  }

  if (loadError) {
    return <Card tone="subtle" className="p-8 text-center text-sm text-content-muted">Your watchlist could not be loaded.</Card>
  }

  if (watchlist.length === 0) {
    return (
      <Card tone="subtle" className="p-8 text-center text-sm text-content-muted">
        No tickers yet. Search above to start watching one.
      </Card>
    )
  }

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {watchlist.map((entry) => (
        <Card
          key={entry.symbol}
          role="button"
          tabIndex={0}
          onClick={() => onOpen(entry.symbol)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault()
              onOpen(entry.symbol)
            }
          }}
          className="cursor-pointer p-4 transition hover:border-primary-border hover:shadow-popover"
        >
          <div className="flex items-start justify-between">
            <div>
              <p className="text-lg font-semibold tracking-tight text-content">{entry.symbol}</p>
              <p className="mt-0.5 text-xs text-content-muted">Threshold ±{entry.threshold_pct}%</p>
            </div>
            <button
              type="button"
              aria-label={`Remove ${entry.symbol}`}
              onClick={(event) => {
                event.stopPropagation()
                void onRemove(entry.symbol)
              }}
              className="rounded-md p-1 text-content-muted transition hover:bg-surface-subtle hover:text-danger"
            >
              <svg viewBox="0 0 20 20" aria-hidden="true" className="size-4 stroke-current">
                <path d="M6 6l8 8M14 6l-8 8" strokeWidth="1.8" strokeLinecap="round" />
              </svg>
            </button>
          </div>
          <div className="mt-3 flex items-end justify-between">
            <p className="text-2xl font-semibold text-content">{formatPrice(entry.last_close)}</p>
            <p className={`text-sm font-semibold ${changeToneClass(entry.last_daily_change_pct)}`}>
              {formatChange(entry.last_daily_change_pct)} <span className="font-normal text-content-muted">today</span>
            </p>
          </div>
          <div className="mt-1 flex justify-end">
            <p className={`text-xs font-medium ${changeToneClass(entry.last_change_pct)}`}>
              {formatChange(entry.last_change_pct)} <span className="font-normal text-content-muted">since watch</span>
            </p>
          </div>
          <div className="mt-3 flex items-center justify-between">
            {entry.last_job_id ? (
              <Badge tone="primary">Report ready</Badge>
            ) : (
              <Badge tone="neutral">Watching</Badge>
            )}
            <span className="text-xs text-content-muted">
              {entry.last_triggered_at ? `Ran ${timeAgo(entry.last_triggered_at)}` : `Checked ${timeAgo(entry.last_checked_at)}`}
            </span>
          </div>
        </Card>
      ))}
    </div>
  )
}

function NewsCorner({ news, hasTickers }: { news: NewsItem[]; hasTickers: boolean }) {
  return (
    <aside>
      <div className="mb-3 flex items-center gap-2">
        <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-primary">News corner</h2>
      </div>
      <Card className="divide-y divide-border">
        {!hasTickers ? (
          <p className="p-4 text-sm text-content-muted">Add a ticker to see its latest news.</p>
        ) : news.length === 0 ? (
          <p className="p-4 text-sm text-content-muted">No recent headlines.</p>
        ) : (
          news.slice(0, 12).map((item, index) => (
            <a
              key={`${item.symbol}-${index}`}
              href={item.link || undefined}
              target="_blank"
              rel="noreferrer"
              className="block p-3 transition hover:bg-surface-subtle"
            >
              <div className="flex items-center gap-2">
                <Badge tone="neutral">{item.symbol}</Badge>
                <span className="truncate text-xs text-content-muted">{item.publisher}</span>
              </div>
              <p className="mt-1 line-clamp-2 text-sm text-content">{item.title}</p>
            </a>
          ))
        )}
      </Card>
    </aside>
  )
}
