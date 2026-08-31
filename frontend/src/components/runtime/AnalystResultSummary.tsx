import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { getJob, listJobEvidence } from '@/api/runtimeClient'
import { runtimeQueryKeys } from '@/api/runtimeQueryKeys'
import type { AnalystOutput } from '@/api/runtimeTypes'
import { Badge, Button, Card } from '@/components/ui'
import { JOB_STATUS_LABEL, JOB_STATUS_TONE } from './tickerFormat'

/** Compact analyst-run summary for a ticker, from its latest auto-run job. */
export function AnalystResultSummary({ jobId }: { jobId: string }) {
  const jobQuery = useQuery({
    queryKey: runtimeQueryKeys.job(jobId),
    queryFn: () => getJob(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'succeeded' || status === 'failed' ? false : 2000
    },
  })

  const job = jobQuery.data
  const isAnalystBundle = job?.result?.kind === 'analyst_bundle'

  const evidenceQuery = useQuery({
    queryKey: runtimeQueryKeys.evidence(jobId),
    queryFn: () => listJobEvidence(jobId),
    enabled: Boolean(job) && (job!.status === 'succeeded' || job!.status === 'failed'),
    retry: 1,
  })

  if (jobQuery.isLoading) {
    return <Card tone="subtle" className="p-4 text-sm text-content-muted">Loading analyst run…</Card>
  }
  if (!job) {
    return <Card tone="subtle" className="p-4 text-sm text-content-muted">Analyst run not found.</Card>
  }

  const reports: AnalystOutput[] = isAnalystBundle
    ? (job.result as { payload: { analyst_reports: AnalystOutput[] } }).payload.analyst_reports
    : []
  const text = job.result?.kind === 'analyst_text' ? job.result.payload.text : null
  const evidenceCount = evidenceQuery.data?.length ?? 0

  return (
    <Card className="p-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Badge tone={JOB_STATUS_TONE[job.status]}>{JOB_STATUS_LABEL[job.status]}</Badge>
          {evidenceCount > 0 ? (
            <span className="text-xs text-content-muted">{evidenceCount} evidence records</span>
          ) : null}
        </div>
        <Link to={`/runs/${job.job_id}`}>
          <Button variant="secondary" size="sm">View full run</Button>
        </Link>
      </div>

      {job.status === 'failed' ? (
        <p className="mt-3 text-sm text-danger">{job.error ?? 'The analyst run failed.'}</p>
      ) : null}

      {reports.length > 0 ? (
        <div className="mt-4 space-y-4">
          {reports.map((report) => (
            <div key={report.analyst}>
              <p className="text-xs font-semibold uppercase tracking-[0.12em] text-primary">
                {report.analyst.replace(/_/g, ' ')}
              </p>
              {report.findings.length > 0 ? (
                <ul className="mt-1.5 space-y-1.5">
                  {report.findings.map((finding) => (
                    <li key={finding.evidence_id} className="flex gap-2 text-sm text-content-secondary">
                      <span className="mt-0.5 shrink-0 text-xs font-medium text-content-muted">
                        {finding.evidence_id}
                      </span>
                      <span>{finding.claim}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1.5 text-sm text-content-muted">
                  No relevant information was found by this analyst.
                </p>
              )}
            </div>
          ))}
        </div>
      ) : text ? (
        <p className="mt-3 whitespace-pre-wrap text-sm text-content-secondary">{text}</p>
      ) : job.status === 'succeeded' ? (
        <p className="mt-3 text-sm text-content-muted">No structured findings in this run.</p>
      ) : (
        <p className="mt-3 text-sm text-content-muted">The analyst team is still working…</p>
      )}
    </Card>
  )
}
