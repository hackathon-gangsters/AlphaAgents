import { env } from '@/config/env'
import type {
  Message,
  RuntimeJob,
  TraceEvent,
  ValidationJobRequest,
  WorkflowKind,
} from '@/api/runtimeTypes'

function base(): string {
  return env.runtimeApiBaseUrl.replace(/\/$/, '')
}

export interface SubmitJobInput {
  message: string
  session_id: string
  history?: Message[]
  skills?: string[]
  workflow_kind?: WorkflowKind
  validation_request?: ValidationJobRequest
}

export async function submitJob(input: SubmitJobInput): Promise<RuntimeJob> {
  const res = await fetch(`${base()}/jobs`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      session_id: input.session_id,
      message: input.message,
      history: input.history ?? [],
      skills: input.skills ?? [],
      workflow_kind: input.workflow_kind ?? 'analyst',
      validation_request: input.validation_request,
    }),
  })
  if (!res.ok) throw new Error(`submit job failed (${res.status})`)
  return (await res.json()) as RuntimeJob
}

export async function listJobs(limit = 50): Promise<RuntimeJob[]> {
  const res = await fetch(`${base()}/jobs?limit=${limit}`)
  if (!res.ok) throw new Error(`list jobs failed (${res.status})`)
  return (await res.json()) as RuntimeJob[]
}

export async function getJob(id: string): Promise<RuntimeJob> {
  const res = await fetch(`${base()}/jobs/${id}`)
  if (!res.ok) throw new Error(`get job failed (${res.status})`)
  return (await res.json()) as RuntimeJob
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
  const source = new EventSource(`${base()}/jobs/${id}/stream`)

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
