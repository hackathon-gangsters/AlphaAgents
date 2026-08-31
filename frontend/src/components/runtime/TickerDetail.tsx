import { useQuery } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { getJob } from '@/api/runtimeClient'
import { runtimeQueryKeys } from '@/api/runtimeQueryKeys'
import { Badge, Button, Card } from '@/components/ui'
import { useTickerNews } from '@/hooks/useTickerNews'
import { useWatchlist } from '@/hooks/useWatchlist'
import { AnalystResultSummary } from './AnalystResultSummary'
import { ResearchHeader } from './ResearchHeader'
import { changeToneClass, formatChange, formatPrice, timeAgo } from './tickerFormat'

export function TickerDetail() {
  const navigate = useNavigate()
  const { symbol: rawSymbol } = useParams<{ symbol: string }>()
  const symbol = (rawSymbol ?? '').toUpperCase()

  const { watchlist, isLoading, runAnalyst, isRunning, runError } = useWatchlist()
  const entry = watchlist.find((item) => item.symbol === symbol)
  const { news } = useTickerNews(symbol ? [symbol] : [])

  const lastJobId = entry?.last_job_id ?? undefined
  const lastJobQuery = useQuery({
    queryKey: runtimeQueryKeys.job(lastJobId),
    queryFn: () => getJob(lastJobId!),
    enabled: Boolean(lastJobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'succeeded' || status === 'failed' ? false : 2000
    },
  })
  const jobStatus = lastJobQuery.data?.status
  const inFlight = jobStatus === 'queued' || jobStatus === 'running'
  const runLabel = inFlight ? 'Analyst running…' : isRunning ? 'Starting…' : 'Run analyst now'

  return (
    <main className="flex h-screen flex-col overflow-hidden bg-canvas text-content">
      <ResearchHeader onHome={() => navigate('/')} />
      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto w-full max-w-5xl">
          <button
            type="button"
            onClick={() => navigate('/?view=watchlist')}
            className="mb-4 text-sm text-content-muted transition hover:text-content"
          >
            ← Back to watchlist
          </button>

          <header className="mb-6 flex items-end justify-between">
            <div>
              <h1 className="text-3xl font-semibold tracking-tight">{symbol}</h1>
              {entry ? (
                <p className="mt-1 text-sm text-content-muted">Threshold ±{entry.threshold_pct}%</p>
              ) : null}
            </div>
            {entry ? (
              <div className="text-right">
                <p className="text-3xl font-semibold">{formatPrice(entry.last_close)}</p>
                <p className={`text-sm font-semibold ${changeToneClass(entry.last_change_pct)}`}>
                  {formatChange(entry.last_change_pct)}
                </p>
              </div>
            ) : null}
          </header>

          {!isLoading && !entry ? (
            <Card tone="subtle" className="p-6 text-sm text-content-muted">
              {symbol} is not on the watchlist.
              <Button className="ml-3" size="sm" variant="secondary" onClick={() => navigate('/?view=watchlist')}>
                Go to watchlist
              </Button>
            </Card>
          ) : null}

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
            <section>
              <div className="mb-3 flex items-center justify-between gap-3">
                <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-primary">
                  Analyst result
                </h2>
                {entry ? (
                  <Button
                    size="sm"
                    onClick={() => void runAnalyst(symbol)}
                    disabled={isRunning || inFlight}
                  >
                    {runLabel}
                  </Button>
                ) : null}
              </div>
              {runError ? <p className="mb-3 text-sm text-danger">{runError}</p> : null}
              {entry?.last_job_id ? (
                <AnalystResultSummary jobId={entry.last_job_id} />
              ) : (
                <Card tone="subtle" className="p-6 text-sm text-content-muted">
                  No analyst run yet. A run starts automatically when {symbol || 'this ticker'} moves past
                  its threshold — or start one from the chatbox on the home page.
                </Card>
              )}
            </section>

            <aside>
              <h2 className="mb-3 text-sm font-semibold uppercase tracking-[0.14em] text-primary">
                News highlights
              </h2>
              <Card className="divide-y divide-border">
                {news.length === 0 ? (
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
                        <Badge tone="neutral">{item.publisher || 'News'}</Badge>
                        {item.published_at ? (
                          <span className="text-xs text-content-muted">
                            {timeAgo(Date.parse(item.published_at) / 1000)}
                          </span>
                        ) : null}
                      </div>
                      <p className="mt-1 text-sm text-content">{item.title}</p>
                      {item.summary ? (
                        <p className="mt-1 line-clamp-2 text-xs text-content-muted">{item.summary}</p>
                      ) : null}
                    </a>
                  ))
                )}
              </Card>
            </aside>
          </div>
        </div>
      </div>
    </main>
  )
}
