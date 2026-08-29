export const runtimeQueryKeys = {
  jobs: ['runtime-jobs'] as const,
  job: (jobId?: string) => ['runtime-job', jobId] as const,
}
