import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { addTicker, getWatchlist, removeTicker, runAnalyst } from '@/api/watchlistClient'
import { runtimeQueryKeys } from '@/api/runtimeQueryKeys'

const WATCHLIST_POLL_MS = 5000

export function useWatchlist() {
  const queryClient = useQueryClient()

  const watchlistQuery = useQuery({
    queryKey: runtimeQueryKeys.watchlist,
    queryFn: getWatchlist,
    refetchInterval: WATCHLIST_POLL_MS,
  })

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: runtimeQueryKeys.watchlist })

  const addMutation = useMutation({
    mutationFn: ({ symbol, thresholdPct }: { symbol: string; thresholdPct: number }) =>
      addTicker(symbol, thresholdPct),
    onSuccess: invalidate,
  })

  const removeMutation = useMutation({
    mutationFn: (symbol: string) => removeTicker(symbol),
    onSuccess: invalidate,
  })

  const runAnalystMutation = useMutation({
    mutationFn: (symbol: string) => runAnalyst(symbol),
    onSuccess: invalidate,
  })

  return {
    watchlist: watchlistQuery.data ?? [],
    isLoading: watchlistQuery.isLoading,
    error: watchlistQuery.error instanceof Error ? watchlistQuery.error.message : null,
    addTicker: (symbol: string, thresholdPct: number) =>
      addMutation.mutateAsync({ symbol, thresholdPct }),
    removeTicker: (symbol: string) => removeMutation.mutateAsync(symbol),
    isAdding: addMutation.isPending,
    addError: addMutation.error instanceof Error ? addMutation.error.message : null,
    runAnalyst: (symbol: string) => runAnalystMutation.mutateAsync(symbol),
    isRunning: runAnalystMutation.isPending,
    runError: runAnalystMutation.error instanceof Error ? runAnalystMutation.error.message : null,
  }
}
