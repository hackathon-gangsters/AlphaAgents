import type { JobStatus } from '@/api/runtimeTypes'

export function formatPrice(value: number | null): string {
  if (value === null || Number.isNaN(value)) return '—'
  return value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

export function formatChange(value: number | null): string {
  if (value === null || Number.isNaN(value)) return '—'
  const sign = value > 0 ? '+' : ''
  return `${sign}${value.toFixed(2)}%`
}

export function changeToneClass(value: number | null): string {
  if (value === null || Number.isNaN(value) || value === 0) return 'text-content-muted'
  return value > 0 ? 'text-success' : 'text-danger'
}

export function timeAgo(epochSeconds: number | null): string {
  if (!epochSeconds) return 'never'
  const deltaMs = Date.now() - epochSeconds * 1000
  const minutes = Math.floor(deltaMs / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

export const JOB_STATUS_TONE: Record<JobStatus, 'neutral' | 'primary' | 'success' | 'warning' | 'danger'> = {
  queued: 'warning',
  running: 'primary',
  succeeded: 'success',
  failed: 'danger',
}

export const JOB_STATUS_LABEL: Record<JobStatus, string> = {
  queued: 'Queued',
  running: 'Analyzing',
  succeeded: 'Report ready',
  failed: 'Run failed',
}
