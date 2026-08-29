import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'

import { getJob, streamJobTrace } from '@/api/runtimeClient'
import type { JobResultEnvelope, TraceEvent, TraceKind } from '@/api/runtimeTypes'
import { ResearchCampaignResultView } from '@/pages/admin/ResearchCampaignResultView'
import { ValidationResultView } from '@/pages/admin/ValidationResultView'
import { runtimeQueryKeys } from '@/api/runtimeQueryKeys'

const KIND_STYLE: Record<TraceKind, { label: string; color: string }> = {
  subagent_start: { label: 'subagent ▶', color: 'text-sky-400' },
  subagent_end: { label: 'subagent ✓', color: 'text-sky-300' },
  tool_call: { label: 'tool →', color: 'text-amber-400' },
  tool_result: { label: 'tool ✓', color: 'text-amber-300' },
  thought: { label: 'thinking', color: 'text-zinc-400' },
  text: { label: 'answer', color: 'text-emerald-300' },
  workflow_stage: { label: 'workflow', color: 'text-violet-300' },
  done: { label: 'done', color: 'text-zinc-500' },
}

function TraceRow({ event }: { event: TraceEvent }) {
  const style = KIND_STYLE[event.kind]
  return (
    <div className="flex gap-3 border-b border-zinc-900 py-1.5">
      <span className={`w-24 shrink-0 font-mono text-xs ${style.color}`}>{style.label}</span>
      <div className="min-w-0 flex-1">
        {event.name && <span className="mr-2 font-medium text-zinc-200">{event.name}</span>}
        {event.text && <span className="whitespace-pre-wrap break-words text-zinc-300">{event.text}</span>}
      </div>
    </div>
  )
}

function ResultView({ result }: { result: JobResultEnvelope }) {
  switch (result.kind) {
    case 'analyst_text':
      return <p className="mt-3 whitespace-pre-wrap text-zinc-100">{result.payload.text}</p>
    case 'validation_run':
      return <ValidationResultView result={result.payload} />
    case 'research_campaign':
      return <ResearchCampaignResultView result={result.payload} />
  }
}

export function AdminJobDetail() {
  const { id = '' } = useParams()
  return <JobDetailView key={id} id={id} />
}

function JobDetailView({ id }: { id: string }) {
  const [events, setEvents] = useState<TraceEvent[]>([])
  const bottomRef = useRef<HTMLDivElement | null>(null)

  const { data: job } = useQuery({
    queryKey: runtimeQueryKeys.job(id),
    queryFn: () => getJob(id),
    refetchInterval: 3000,
    enabled: Boolean(id),
  })

  useEffect(() => {
    const stop = streamJobTrace(id, (event) => {
      if (event.kind !== 'done') setEvents((previous) => [...previous, event])
    })
    return stop
  }, [id])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [events.length])

  return (
    <main className="min-h-screen bg-zinc-950 p-6 text-zinc-100">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/admin" className="text-sm text-indigo-400 hover:underline">← All jobs</Link>
          <h1 className="mt-1 font-mono text-lg">{id}</h1>
        </div>
        {job && <span className="text-sm text-zinc-400">{job.status} · {job.spec.workflow_kind} · {job.spec.session_id}</span>}
      </header>

      {job && (
        <section className="mb-4 rounded border border-zinc-800 bg-zinc-900/50 p-3">
          <p className="text-sm text-zinc-400">Task</p>
          <p className="text-zinc-200">{job.spec.message}</p>
          {job.result && <><p className="mt-3 text-sm text-zinc-400">Result</p><ResultView result={job.result} /></>}
          {job.error && <p className="mt-3 text-rose-400">Error: {job.error}</p>}
        </section>
      )}

      <section>
        <h2 className="mb-2 text-sm font-semibold text-zinc-300">Live activity ({events.length})</h2>
        <div className="rounded border border-zinc-800 bg-black/40 p-3">
          {events.length === 0 && <p className="text-zinc-500">Waiting for agent activity…</p>}
          {events.map((event, index) => <TraceRow key={`${event.ts}-${index}`} event={event} />)}
          <div ref={bottomRef} />
        </div>
      </section>
    </main>
  )
}
