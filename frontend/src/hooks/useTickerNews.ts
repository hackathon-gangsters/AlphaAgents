import { useQuery } from '@tanstack/react-query'
import { getNews } from '@/api/watchlistClient'
import { runtimeQueryKeys } from '@/api/runtimeQueryKeys'

const NEWS_POLL_MS = 60_000

/**
 * Latest headlines for the given symbols (news corner: all watched symbols;
 * detail: a single symbol). Polls at a slower cadence than the watchlist since
 * news changes far less often than price bookkeeping.
 */
export function useTickerNews(symbols: string[], limit = 8) {
  const query = useQuery({
    queryKey: runtimeQueryKeys.news(symbols),
    queryFn: () => getNews(symbols, limit),
    enabled: symbols.length > 0,
    refetchInterval: NEWS_POLL_MS,
    staleTime: 30_000,
  })

  return {
    news: query.data ?? [],
    isLoading: query.isLoading,
    error: query.error instanceof Error ? query.error.message : null,
  }
}
