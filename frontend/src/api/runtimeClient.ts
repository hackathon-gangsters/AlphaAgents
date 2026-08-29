import { env } from '@/config/env'
import type { Message, RuntimeJob, TraceEvent } from '@/api/runtimeTypes'

function base(): string {
  return env.runtimeApiBaseUrl.replace(/\/$/, '')
}

function runtimeUrl(path: string): string {
  return `${base()}${path}`
}

async function responseError(response: Response, operation: string): Promise<Error> {
  const fallback = `${operation} failed (${response.status})`
  try {
    const body = await response.json() as { detail?: unknown }
    return new Error(typeof body.detail === 'string' ? body.detail : fallback)
  } catch {
    return new Error(fallback)
  }
}

async function requestJson<T>(path: string, operation: string, init?: RequestInit): Promise<T> {
  const response = await fetch(runtimeUrl(path), init)
  if (!response.ok) throw await responseError(response, operation)
  return await response.json() as T
}

export interface SubmitJobInput {
  message: string
  session_id: string
  history?: Message[]
  skills?: string[]
}

export async function submitJob(input: SubmitJobInput): Promise<RuntimeJob> {
  return requestJson<RuntimeJob>('/jobs', 'Submit job', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      session_id: input.session_id,
      message: input.message,
      history: input.history ?? [],
      skills: input.skills ?? [],
    }),
  })
}

export async function listJobs(limit = 50): Promise<RuntimeJob[]> {
  return requestJson<RuntimeJob[]>(`/jobs?limit=${limit}`, 'List jobs')
}

export async function getJob(id: string): Promise<RuntimeJob> {
  return requestJson<RuntimeJob>(`/jobs/${id}`, 'Get job')
}

/**
 * Subscribe to a job's live trace stream (SSE). Replays stored events, then
 * tails new ones until a terminal `done` event. Returns an unsubscribe fn.
 */
export function streamJobTrace(
  id: string,
  onEvent: (event: TraceEvent) => void,
  onDone?: () => void,
): () => void {
  const source = new EventSource(runtimeUrl(`/jobs/${id}/stream`))

  source.onmessage = (message: MessageEvent<string>) => {
    try {
      const event = JSON.parse(message.data) as TraceEvent
      onEvent(event)
      if (event.kind === 'done') {
        source.close()
        onDone?.()
      }
    } catch {
      /* ignore malformed frames */
    }
  }

  source.onerror = () => {
    /* browser auto-reconnects; nothing to do */
  }

  return () => source.close()
}
