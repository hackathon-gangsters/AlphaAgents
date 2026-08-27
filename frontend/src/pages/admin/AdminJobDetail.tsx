import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'

import { getJob, streamJobTrace } from '@/api/runtimeClient'
import type {
  CompiledEvidenceView,
  JobResultEnvelope,
  TraceEvent,
  TraceKind,
  ValidationRunResult,
} from '@/api/runtimeTypes'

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

function json(value: unknown): string {
  return JSON.stringify(value, null, 2) ?? ''
}

function TraceRow({ event }: { event: TraceEvent }) {
  const style = KIND_STYLE[event.kind]
  return (
    <div className="flex gap-3 border-b border-zinc-900 py-1.5">
      <span className={`w-24 shrink-0 font-mono text-xs ${style.color}`}>
        {style.label}
      </span>
      <div className="min-w-0 flex-1">
        {event.name && <span className="mr-2 font-medium text-zinc-200">{event.name}</span>}
        {event.text && (
          <span className="whitespace-pre-wrap break-words text-zinc-300">{event.text}</span>
        )}
      </div>
    </div>
  )
}

function EvidenceView({ view }: { view: CompiledEvidenceView }) {
  return (
    <details className="rounded border border-zinc-800 bg-zinc-950/60 p-3">
      <summary className="cursor-pointer list-none text-sm text-zinc-200 marker:hidden">
        <span className="mr-2 rounded bg-zinc-800 px-2 py-0.5 font-mono text-xs text-zinc-400">
          {view.view_type}
        </span>
        {view.evidence_ref}
      </summary>
      <p className="mt-2 text-xs text-zinc-500">
        Cited by {view.conclusion_ids.join(', ')}
      </p>
      <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap rounded bg-black/40 p-3 text-xs text-zinc-300">
        {json(view.data)}
      </pre>
    </details>
  )
}

function ValidationResultView({ result }: { result: ValidationRunResult }) {
  const { experiment, investigator_reports: reports, verdict, report } = result
  const snapshot = experiment.data_snapshot

  return (
    <div className="mt-3 space-y-5">
      <section className="rounded border border-violet-800/80 bg-violet-950/20 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-sm text-violet-200">Validation verdict</p>
            <p className="mt-1 text-xl font-semibold text-white">{verdict.outcome}</p>
          </div>
          <span className="rounded bg-zinc-800 px-2 py-1 font-mono text-xs text-zinc-300">
            {experiment.status}
          </span>
        </div>
        <p className="mt-3 whitespace-pre-wrap text-sm text-zinc-200">{verdict.reasoning}</p>
        {verdict.limitations.length > 0 && (
          <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-amber-200">
            {verdict.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}
          </ul>
        )}
      </section>

      <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
        <h2 className="font-medium text-zinc-100">Experiment and data provenance</h2>
        <dl className="mt-3 grid gap-3 text-sm md:grid-cols-2">
          <Metric label="Experiment" value={experiment.experiment_id} />
          <Metric label="Hypothesis" value={experiment.hypothesis_id} />
          <Metric label="Specification hash" value={experiment.spec_hash} mono />
          <Metric label="Data hash" value={snapshot?.data_hash ?? 'No completed snapshot'} mono />
        </dl>
        {snapshot && (
          <>
            <p className="mt-4 text-sm text-zinc-300">
              {snapshot.request.test_start_date} to {snapshot.request.test_end_date} · {snapshot.provider} {snapshot.provider_library_version}
            </p>
            <p className="mt-1 text-xs text-zinc-500">{snapshot.request.date_selection_rationale}</p>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-zinc-800 text-zinc-500">
                  <tr>
                    <th className="px-2 py-2">Symbol</th>
                    <th className="px-2 py-2">Coverage</th>
                    <th className="px-2 py-2">Rows</th>
                    <th className="px-2 py-2">In window</th>
                  </tr>
                </thead>
                <tbody>
                  {snapshot.coverage.map((item) => (
                    <tr key={item.symbol} className="border-b border-zinc-900 text-zinc-300">
                      <td className="px-2 py-2 font-mono">{item.symbol}</td>
                      <td className="px-2 py-2">{item.actual_start_date ?? '—'} to {item.actual_end_date ?? '—'}</td>
                      <td className="px-2 py-2">{item.observation_count}</td>
                      <td className="px-2 py-2">{item.has_test_window_data ? 'yes' : 'no'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        {experiment.failure && (
          <p className="mt-4 rounded border border-rose-900 bg-rose-950/40 p-3 text-sm text-rose-200">
            {experiment.failure.stage}: {experiment.failure.message}
          </p>
        )}
      </section>

      {reports.length > 0 && (
        <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="font-medium text-zinc-100">Investigator conclusions</h2>
          <div className="mt-3 grid gap-3 lg:grid-cols-3">
            {reports.map((investigator) => (
              <article key={investigator.investigator} className="rounded border border-zinc-800 bg-zinc-950/60 p-3">
                <h3 className="font-medium capitalize text-indigo-200">{investigator.investigator}</h3>
                <div className="mt-3 space-y-3">
                  {investigator.conclusions.map((conclusion) => (
                    <div key={conclusion.conclusion_id}>
                      <p className="text-sm text-zinc-200">{conclusion.text}</p>
                      <p className="mt-1 font-mono text-xs text-zinc-500">{conclusion.evidence_refs.join(', ')}</p>
                    </div>
                  ))}
                </div>
              </article>
            ))}
          </div>
        </section>
      )}

      {report.views.length > 0 && (
        <section className="rounded border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="font-medium text-zinc-100">Compiled evidence</h2>
          <p className="mt-1 text-sm text-zinc-400">Every view below is a cited canonical evidence path; no new calculations are added here.</p>
          <div className="mt-3 space-y-3">{report.views.map((view) => <EvidenceView key={view.evidence_ref} view={view} />)}</div>
        </section>
      )}

      <details className="rounded border border-zinc-800 bg-zinc-900/30 p-4">
        <summary className="cursor-pointer text-sm text-zinc-300">View canonical validation result JSON</summary>
        <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap rounded bg-black/40 p-3 text-xs text-zinc-300">{json(result)}</pre>
      </details>
    </div>
  )
}

function Metric({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="text-xs text-zinc-500">{label}</dt>
      <dd className={`mt-1 break-all text-zinc-200 ${mono ? 'font-mono text-xs' : ''}`}>{value}</dd>
    </div>
  )
}

function ResultView({ result }: { result: JobResultEnvelope }) {
  if (result.kind === 'analyst_text') {
    return <p className="mt-3 whitespace-pre-wrap text-zinc-100">{result.payload.text}</p>
  }
  return <ValidationResultView result={result.payload} />
}

export function AdminJobDetail() {
  const { id = '' } = useParams()
  // Key by id so state (events) resets cleanly when navigating between jobs.
  return <JobDetailView key={id} id={id} />
}

function JobDetailView({ id }: { id: string }) {
  const [events, setEvents] = useState<TraceEvent[]>([])
  const bottomRef = useRef<HTMLDivElement | null>(null)

  const { data: job } = useQuery({
    queryKey: ['runtime-job', id],
    queryFn: () => getJob(id),
    refetchInterval: 3000,
    enabled: Boolean(id),
  })

  useEffect(() => {
    const stop = streamJobTrace(id, (event) => {
      if (event.kind === 'done') return
      setEvents((prev) => [...prev, event])
    })
    return stop
  }, [id])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [events.length])

  return (
    <main className="min-h-screen bg-zinc-950 p-6 text-zinc-100">
      <header className="mb-4 flex items-center justify-between">
        <div>
          <Link to="/admin" className="text-sm text-indigo-400 hover:underline">
            ← All jobs
          </Link>
          <h1 className="mt-1 font-mono text-lg">{id}</h1>
        </div>
        {job && (
          <span className="text-sm text-zinc-400">
            {job.status} · {job.spec.session_id}
          </span>
        )}
      </header>

      {job && (
        <section className="mb-4 rounded border border-zinc-800 bg-zinc-900/50 p-3">
          <p className="text-sm text-zinc-400">Task</p>
          <p className="text-zinc-200">{job.spec.message}</p>
          {job.result && (
            <>
              <p className="mt-3 text-sm text-zinc-400">Result</p>
              <ResultView result={job.result} />
            </>
          )}
          {job.error && <p className="mt-3 text-rose-400">Error: {job.error}</p>}
        </section>
      )}

      <section>
        <h2 className="mb-2 text-sm font-semibold text-zinc-300">
          Live activity ({events.length})
        </h2>
        <div className="rounded border border-zinc-800 bg-black/40 p-3">
          {events.length === 0 && (
            <p className="text-zinc-500">Waiting for agent activity…</p>
          )}
          {events.map((event, i) => (
            <TraceRow key={`${event.ts}-${i}`} event={event} />
          ))}
          <div ref={bottomRef} />
        </div>
      </section>
    </main>
  )
}
