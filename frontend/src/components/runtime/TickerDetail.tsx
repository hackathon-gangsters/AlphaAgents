import { useQuery } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { getJob, listJobs } from '@/api/runtimeClient'
import { runtimeQueryKeys } from '@/api/runtimeQueryKeys'
import { Badge, Button, Card } from '@/components/ui'
import { useTickerNews } from '@/hooks/useTickerNews'
import { useWatchlist } from '@/hooks/useWatchlist'
import { AnalystResultSummary } from './AnalystResultSummary'
import { ProductNavigation } from './ProductNavigation'
import { changeToneClass, formatChange, formatPrice, timeAgo } from './tickerFormat'

export function TickerDetail() {
  const navigate = useNavigate()
  const { symbol: rawSymbol } = useParams<{ symbol: string }>()
  const symbol = (rawSymbol ?? '').toUpperCase()

  const { watchlist, isLoading, runAnalyst, isRunning, runError } = useWatchlist()
  const entry = watchlist.find((item) => item.symbol === symbol)
  const { news } = useTickerNews(symbol ? [symbol] : [])
  const jobsQuery = useQuery({
    queryKey: runtimeQueryKeys.jobs,
    queryFn: () => listJobs(50),
    refetchInterval: 3000,
  })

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
      <ProductNavigation
        activeView="watchlist"
        jobs={jobsQuery.data ?? []}
        onResearch={() => navigate('/')}
        onWatchlist={() => navigate('/?view=watchlist')}
        onSelectRun={(jobId) => navigate(`/runs/${jobId}`)}
      />
      <div className="flex-1 overflow-y-auto px-4 pb-12 pt-7 sm:px-6 sm:pt-9">
        <div className="mx-auto w-full max-w-5xl">
          <button
            type="button"
            onClick={() => navigate('/?view=watchlist')}
            className="group mb-5 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-content-muted transition hover:text-content"
          >
            <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" className="size-4 stroke-current">
              <path d="M10.5 3.5 6 8l4.5 4.5M6.5 8h6" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            Back to watchlist
          </button>

          <header className="mb-8 flex flex-col gap-5 border-b border-border pb-7 sm:flex-row sm:items-end sm:justify-between">
            <div className="min-w-0">
              <div className="flex items-center gap-3">
                <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">{symbol}</h1>
                {entry ? <Badge tone={inFlight ? 'primary' : 'neutral'}>{inFlight ? 'Analyzing' : 'Watching'}</Badge> : null}
              </div>
              {entry ? (
                <p className="mt-2 text-sm text-content-muted">
                  Automatic analyst monitoring
                  {entry.last_checked_at ? ` · Checked ${timeAgo(entry.last_checked_at)}` : ''}
                </p>
              ) : null}
            </div>
            {entry ? (
              <div className="flex items-end gap-6 sm:text-right">
                <div>
                  <p className="text-xs font-medium text-content-muted">Today</p>
                  <p className={`mt-1 text-sm font-semibold ${changeToneClass(entry.last_daily_change_pct)}`}>
                    {formatChange(entry.last_daily_change_pct)}
                  </p>
                </div>
                <div>
                  <p className="text-3xl font-semibold tabular-nums">{formatPrice(entry.last_close)}</p>
                  <p className={`mt-0.5 text-sm font-semibold ${changeToneClass(entry.last_change_pct)}`}>
                    {formatChange(entry.last_change_pct)} since watch
                  </p>
                </div>
              </div>
            ) : null}
          </header>

          {isLoading ? (
            <Card tone="subtle" className="mb-6 p-6 text-sm text-content-muted">
              Loading {symbol || 'ticker'}…
            </Card>
          ) : null}

          {!isLoading && !entry ? (
            <Card tone="subtle" className="mb-6 flex flex-col items-start gap-4 p-6 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="font-semibold text-content">This ticker is not being watched</p>
                <p className="mt-1 text-sm text-content-muted">Add {symbol} from your watchlist to monitor its price and analyst activity.</p>
              </div>
              <Button size="sm" variant="secondary" onClick={() => navigate('/?view=watchlist')}>
                Go to watchlist
              </Button>
            </Card>
          ) : null}

          {!isLoading && entry ? (
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-10">
            <section className="min-w-0">
              <div className="mb-4 flex items-start justify-between gap-4">
                <div>
                  <h2 className="text-lg font-semibold tracking-tight">Latest analyst report</h2>
                  <p className="mt-1 text-sm text-content-muted">What is driving the move, backed by current evidence.</p>
                </div>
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
                  a material move — or run one now.
                </Card>
              )}
            </section>

            <aside className="min-w-0">
              <div className="mb-4">
                <h2 className="text-lg font-semibold tracking-tight">Recent news</h2>
                <p className="mt-1 text-sm text-content-muted">Headlines related to {symbol}.</p>
              </div>
              <Card className="divide-y divide-border overflow-hidden">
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
          ) : null}
        </div>
      </div>
    </main>
  )
}
