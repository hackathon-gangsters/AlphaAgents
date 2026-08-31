import type { RuntimeJob } from '@/api/runtimeTypes'
import { RunSelector } from './RunSelector'

type ProductView = 'research' | 'watchlist'

interface ProductNavigationProps {
  activeView: ProductView
  jobs: RuntimeJob[]
  onResearch: () => void
  onWatchlist: () => void
  onSelectRun: (jobId: string) => void
}

export function ProductNavigation({
  activeView,
  jobs,
  onResearch,
  onWatchlist,
  onSelectRun,
}: ProductNavigationProps) {
  return (
    <nav className="shrink-0 px-4 pt-4 sm:px-6 sm:pt-6" aria-label="Primary navigation">
      <div className="mx-auto flex w-fit items-center gap-2">
        <div className="flex rounded-xl border border-border bg-transparent p-1">
          <button
            type="button"
            aria-current={activeView === 'research' ? 'page' : undefined}
            onClick={onResearch}
            className={`inline-flex h-8 items-center gap-2 rounded-lg border px-4 text-sm font-semibold transition ${
              activeView === 'research'
                ? 'border-primary-border bg-primary-soft text-primary-hover'
                : 'border-transparent text-content-muted hover:border-primary-border hover:text-content'
            }`}
          >
            <span aria-hidden="true" className="size-1.5 rounded-full bg-brand-blue" />
            Research
          </button>
          <button
            type="button"
            aria-current={activeView === 'watchlist' ? 'page' : undefined}
            onClick={onWatchlist}
            className={`inline-flex h-8 items-center gap-2 rounded-lg border px-4 text-sm font-semibold transition ${
              activeView === 'watchlist'
                ? 'border-brand-green-border bg-brand-green-soft text-content'
                : 'border-transparent text-content-muted hover:border-primary-border hover:text-content'
            }`}
          >
            <span aria-hidden="true" className="size-1.5 rounded-full bg-brand-green" />
            Watchlist
          </button>
        </div>
        <RunSelector
          jobs={jobs}
          onSelect={onSelectRun}
          align="right"
          trigger="icon"
          iconSize="md"
          showEmptyTrigger
        />
      </div>
    </nav>
  )
}
