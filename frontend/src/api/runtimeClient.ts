import { env } from '@/config/env'
import type {
  AnalystEvidenceRecord,
  Message,
  ResearchJobRequest,
  RuntimeJob,
  TraceEvent,
  ValidationJobRequest,
  WorkflowKind,
} from '@/api/runtimeTypes'

function base(): string {
  return env.runtimeApiBaseUrl.replace(/\/$/, '')
}

function runtimeUrl(path: string): string {
  return `${base()}${path}`
}

async function responseError(response: Response, operation: string): Promise<Error> {
  const fallback = `${operation} failed (${response.status})`
  try {
    const body: unknown = await response.json()
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = body.detail
      if (typeof detail === 'string') return new Error(detail)
      return new Error(`${fallback}: ${JSON.stringify(detail)}`)
    }
  } catch {
    // The runtime can return an empty or non-JSON error response.
  }
  return new Error(fallback)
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
  workflow_kind?: WorkflowKind
  validation_request?: ValidationJobRequest
  research_request?: ResearchJobRequest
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
      workflow_kind: input.workflow_kind ?? 'analyst',
      validation_request: input.validation_request,
      research_request: input.research_request,
    }),
  })
}

export async function listJobs(limit = 50): Promise<RuntimeJob[]> {
  return requestJson<RuntimeJob[]>(`/jobs?limit=${limit}`, 'List jobs')
}

export async function getJob(id: string): Promise<RuntimeJob> {
  return requestJson<RuntimeJob>(`/jobs/${id}`, 'Get job')
}

export async function listJobEvidence(id: string): Promise<AnalystEvidenceRecord[]> {
  return requestJson<AnalystEvidenceRecord[]>(`/jobs/${encodeURIComponent(id)}/evidence`, 'Load job evidence')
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
