import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { listJobs } from '@/api/runtimeClient'
import { runtimeQueryKeys } from '@/api/runtimeQueryKeys'
import type { JobStatus } from '@/api/runtimeTypes'

const STATUS_COLOR: Record<JobStatus, string> = {
  queued: 'bg-zinc-600',
  running: 'bg-amber-600',
  succeeded: 'bg-emerald-600',
  failed: 'bg-rose-600',
}

function StatusBadge({ status }: { status: JobStatus }) {
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium text-white ${STATUS_COLOR[status]}`}>
      {status}
    </span>
  )
}

function formatTimestamp(timestamp: number): string {
  return new Date(timestamp * 1000).toLocaleString()
}

export function AdminJobs() {
  const { data: jobs, isLoading, error } = useQuery({
    queryKey: runtimeQueryKeys.jobs,
    queryFn: () => listJobs(50),
    refetchInterval: 3000,
  })

  return (
    <main className="min-h-screen bg-zinc-950 p-6 text-zinc-100">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs font-medium uppercase tracking-widest text-zinc-500">Admin</p>
          <h1 className="mt-1 text-xl font-semibold">Agent Runtime — Jobs</h1>
        </div>
        <div className="flex items-center gap-4">
          <Link
            to="/admin/chat"
            className="rounded bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
          >
            ＋ New test chat
          </Link>
          <Link
            to="/admin/full-flow"
            className="rounded border border-amber-500/70 px-3 py-1.5 text-sm font-medium text-amber-200 hover:bg-amber-500/10"
          >
            ＋ Full Flow
          </Link>
          <Link
            to="/admin/validation"
            className="rounded border border-indigo-500/70 px-3 py-1.5 text-sm font-medium text-indigo-200 hover:bg-indigo-500/10"
          >
            ＋ Validation run
          </Link>
          <Link
            to="/admin/research"
            className="rounded border border-emerald-500/70 px-3 py-1.5 text-sm font-medium text-emerald-200 hover:bg-emerald-500/10"
          >
            ＋ Research campaign
          </Link>
          <Link to="/" className="text-sm text-indigo-400 hover:underline">
            ← Back to product
          </Link>
        </div>
      </header>

      {isLoading && <p className="text-zinc-400">Loading jobs…</p>}
      {error && <p className="text-rose-400">Failed to load jobs: {(error as Error).message}</p>}
      {jobs && jobs.length === 0 && (
        <p className="text-zinc-400">No jobs yet. Submit one to the runtime API.</p>
      )}

      {jobs && jobs.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-zinc-800 text-left text-zinc-400">
                <th className="py-2 pr-4">Job</th>
                <th className="py-2 pr-4">Session</th>
                <th className="py-2 pr-4">Workflow</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 pr-4">Created</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => (
                <tr key={job.job_id} className="border-b border-zinc-900 hover:bg-zinc-900">
                  <td className="py-2 pr-4">
                    <Link to={`/admin/${job.job_id}`} className="font-mono text-indigo-400 hover:underline">
                      {job.job_id.slice(0, 12)}…
                    </Link>
                  </td>
                  <td className="py-2 pr-4 text-zinc-300">{job.spec.session_id}</td>
                  <td className="py-2 pr-4 font-mono text-xs text-zinc-400">{job.spec.workflow_kind}</td>
                  <td className="py-2 pr-4"><StatusBadge status={job.status} /></td>
                  <td className="py-2 pr-4 text-zinc-400">{formatTimestamp(job.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  )
}
