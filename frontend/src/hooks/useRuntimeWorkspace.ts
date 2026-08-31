import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getJob, listJobEvidence, listJobs, streamJobTrace, submitJob } from '@/api/runtimeClient'
import { runtimeQueryKeys } from '@/api/runtimeQueryKeys'
import type { RuntimeJob, TraceEvent } from '@/api/runtimeTypes'
import { mapRuntimeJobToWorkflow } from '@/api/runtimeWorkflowAdapter'

interface TraceState {
  jobId?: string
  events: TraceEvent[]
}

const EMPTY_TRACE: TraceEvent[] = []

const eventKey = (event: TraceEvent): string =>
  `${event.ts}|${event.kind}|${event.actor}|${event.execution_id ?? ''}|${event.attempt ?? ''}|${event.name ?? ''}|${event.text ?? ''}`

export function useRuntimeWorkspace(selectedJobId?: string) {
  const queryClient = useQueryClient()
  const [traceState, setTraceState] = useState<TraceState>({ events: [] })
  const eventKeysRef = useRef(new Set<string>())
  const sessionIdRef = useRef(crypto.randomUUID())

  const jobsQuery = useQuery({
    queryKey: runtimeQueryKeys.jobs,
    queryFn: () => listJobs(50),
    refetchInterval: 3000,
  })

  const jobQuery = useQuery({
    queryKey: runtimeQueryKeys.job(selectedJobId),
    queryFn: () => getJob(selectedJobId!),
    enabled: Boolean(selectedJobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'succeeded' || status === 'failed' ? false : 1500
    },
  })

  const shouldFetchEvidence = Boolean(
    selectedJobId
    && jobQuery.data
    && (jobQuery.data.spec.workflow_kind === 'analyst' || jobQuery.data.spec.workflow_kind === 'full'),
  )
  const evidenceQuery = useQuery({
    queryKey: runtimeQueryKeys.evidence(selectedJobId),
    queryFn: () => listJobEvidence(selectedJobId!),
    enabled: shouldFetchEvidence,
    retry: 1,
    refetchInterval: () => {
      const status = jobQuery.data?.status
      return status === 'succeeded' || status === 'failed' ? false : 2000
    },
  })

  const submitMutation = useMutation({
    mutationFn: (message: string) => submitJob({
      message,
      session_id: sessionIdRef.current,
      workflow_kind: 'full',
    }),
    onSuccess: (job) => {
      queryClient.setQueryData(runtimeQueryKeys.job(job.job_id), job)
      void queryClient.invalidateQueries({ queryKey: runtimeQueryKeys.jobs })
    },
  })

  useEffect(() => {
    eventKeysRef.current = new Set()
    if (!selectedJobId) return

    return streamJobTrace(
      selectedJobId,
      (event) => {
        const key = eventKey(event)
        if (eventKeysRef.current.has(key)) return
        eventKeysRef.current.add(key)
        setTraceState((current) => ({
          jobId: selectedJobId,
          events: current.jobId === selectedJobId
            ? [...current.events, event]
            : [event],
        }))
        const analystCompleted = event.kind === 'workflow_stage'
          && event.name?.endsWith('_analyst')
          && event.text?.split(';', 1)[0]?.trim() === 'completed'
        if (analystCompleted) {
          void queryClient.invalidateQueries({ queryKey: runtimeQueryKeys.evidence(selectedJobId) })
        }
      },
      () => {
        void queryClient.invalidateQueries({ queryKey: runtimeQueryKeys.job(selectedJobId) })
        void queryClient.invalidateQueries({ queryKey: runtimeQueryKeys.evidence(selectedJobId) })
        void queryClient.invalidateQueries({ queryKey: runtimeQueryKeys.jobs })
      },
    )
  }, [queryClient, selectedJobId])

  const submit = async (message: string): Promise<RuntimeJob | null> => {
    const question = message.trim()
    if (!question || submitMutation.isPending) return null

    try {
      return await submitMutation.mutateAsync(question)
    } catch {
      return null
    }
  }

  const trace = traceState.jobId === selectedJobId ? traceState.events : EMPTY_TRACE
  const evidenceStatus = !shouldFetchEvidence
    ? 'ready'
    : evidenceQuery.isError
      ? 'error'
      : evidenceQuery.isPending || (jobQuery.data?.status !== 'succeeded' && jobQuery.data?.status !== 'failed')
        ? 'loading'
        : 'ready'
  const evidenceError = evidenceQuery.error instanceof Error ? evidenceQuery.error.message : null
  const workflow = useMemo(
    () => jobQuery.data
      ? mapRuntimeJobToWorkflow(
          jobQuery.data,
          trace,
          evidenceQuery.data ?? [],
          evidenceStatus,
          evidenceError,
        )
      : null,
    [evidenceError, evidenceQuery.data, evidenceStatus, jobQuery.data, trace],
  )

  return {
    jobs: jobsQuery.data ?? [],
    jobsError: jobsQuery.error as Error | null,
    isLoadingJobs: jobsQuery.isLoading,
    job: jobQuery.data ?? null,
    workflow,
    trace,
    isLoadingJob: jobQuery.isLoading,
    jobError: jobQuery.error as Error | null,
    isSubmitting: submitMutation.isPending,
    submissionError: submitMutation.error instanceof Error ? submitMutation.error.message : null,
    submit,
  }
}
