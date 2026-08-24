import { env } from '@/config/env'

function buildApiUrl(path: string): string {
  const baseUrl = env.apiBaseUrl.replace(/\/$/, '')

  if (!baseUrl) return path

  const isAbsolute = baseUrl.startsWith('http://') || baseUrl.startsWith('https://')
  if (isAbsolute) return `${baseUrl}${path}`

  // Prevent duplicated prefixes like "/api" + "/api/chat".
  if (path === baseUrl || path.startsWith(`${baseUrl}/`)) return path

  return `${baseUrl}${path}`
}

export async function apiRequest<TResponse>(path: string, init?: RequestInit): Promise<TResponse> {
  const response = await fetch(buildApiUrl(path), {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  })

  if (!response.ok) {
    const message = await response.text()
    throw new Error(`API request failed (${response.status}): ${message}`)
  }

  return (await response.json()) as TResponse
}
