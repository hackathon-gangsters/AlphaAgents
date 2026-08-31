import { env } from '@/config/env'
import type { NewsItem, SymbolHit, WatchEntry } from '@/api/runtimeTypes'

function base(): string {
  return env.runtimeApiBaseUrl.replace(/\/$/, '')
}

async function responseError(response: Response, operation: string): Promise<Error> {
  const fallback = `${operation} failed (${response.status})`
  try {
    const body: unknown = await response.json()
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail
      if (typeof detail === 'string') return new Error(detail)
      return new Error(`${fallback}: ${JSON.stringify(detail)}`)
    }
  } catch {
    // Empty/non-JSON error body.
  }
  return new Error(fallback)
}

async function requestJson<T>(path: string, operation: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${base()}${path}`, init)
  if (!response.ok) throw await responseError(response, operation)
  return (await response.json()) as T
}

export async function getWatchlist(): Promise<WatchEntry[]> {
  return requestJson<WatchEntry[]>('/watchlist', 'List watchlist')
}

export async function addTicker(symbol: string, thresholdPct: number): Promise<WatchEntry> {
  return requestJson<WatchEntry>('/watchlist', 'Add ticker', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ symbol, threshold_pct: thresholdPct }),
  })
}

export async function runAnalyst(symbol: string): Promise<WatchEntry> {
  return requestJson<WatchEntry>(
    `/watchlist/${encodeURIComponent(symbol)}/run`,
    'Run analyst',
    { method: 'POST' },
  )
}

export async function removeTicker(symbol: string): Promise<void> {
  const response = await fetch(`${base()}/watchlist/${encodeURIComponent(symbol)}`, {
    method: 'DELETE',
  })
  if (!response.ok && response.status !== 404) {
    throw await responseError(response, 'Remove ticker')
  }
}

export async function searchSymbols(query: string, limit = 10): Promise<SymbolHit[]> {
  const trimmed = query.trim()
  if (!trimmed) return []
  const params = new URLSearchParams({ q: trimmed, limit: String(limit) })
  return requestJson<SymbolHit[]>(`/symbols?${params.toString()}`, 'Search symbols')
}

export async function getNews(symbols: string[], limit = 8): Promise<NewsItem[]> {
  if (symbols.length === 0) return []
  const params = new URLSearchParams({ symbols: symbols.join(','), limit: String(limit) })
  return requestJson<NewsItem[]>(`/news?${params.toString()}`, 'Load news')
}
