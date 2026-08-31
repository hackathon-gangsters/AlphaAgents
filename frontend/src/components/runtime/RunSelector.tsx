import { useEffect, useRef, useState } from 'react'
import type { RuntimeJob } from '@/api/runtimeTypes'
import { Badge, Button } from '@/components/ui'
import { DisclosureChevron } from './DisclosureChevron'

const JOB_TONE = {
  queued: 'neutral',
  running: 'primary',
  succeeded: 'success',
  failed: 'danger',
} as const

const JOB_LABEL = {
  queued: 'Pending',
  running: 'Running',
  succeeded: 'Completed',
  failed: 'Failed',
} as const

interface RunSelectorProps {
  jobs: RuntimeJob[]
  selectedJobId?: string
  onSelect: (jobId: string) => void
  align?: 'left' | 'right'
  onNewRun?: () => void
  trigger?: 'label' | 'icon'
  showEmptyTrigger?: boolean
}

function runLabel(job: RuntimeJob, runNumber: number): string {
  const question = job.spec.message.trim()
  return question || `Run ${runNumber}`
}

export function RunSelector({
  jobs,
  selectedJobId,
  onSelect,
  align = 'left',
  onNewRun,
  trigger = 'label',
  showEmptyTrigger = false,
}: RunSelectorProps) {
  const [isOpen, setIsOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const selectedIndex = jobs.findIndex((job) => job.job_id === selectedJobId)
  const selectedJob = selectedIndex >= 0 ? jobs[selectedIndex] : undefined
  const selectedRunNumber = selectedIndex >= 0 ? jobs.length - selectedIndex : undefined

  useEffect(() => {
    const closeOnOutsideClick = (event: MouseEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) setIsOpen(false)
    }
    document.addEventListener('mousedown', closeOnOutsideClick)
    return () => document.removeEventListener('mousedown', closeOnOutsideClick)
  }, [])

  if (jobs.length === 0 && !onNewRun && !showEmptyTrigger) return null

  return (
    <div ref={containerRef} className="relative">
      <Button
        variant="secondary"
        size={trigger === 'icon' ? 'icon' : 'sm'}
        aria-expanded={isOpen}
        aria-haspopup="menu"
        aria-label={trigger === 'icon' ? 'Open run menu' : undefined}
        onClick={() => setIsOpen((open) => !open)}
        className={trigger === 'icon' ? 'shrink-0' : 'group max-w-56 justify-between gap-2'}
      >
        {trigger === 'icon' ? (
          <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" className="size-4" stroke="currentColor" strokeWidth="1.5">
            <rect x="2.25" y="2.25" width="4.5" height="4.5" rx="0.75" />
            <rect x="9.25" y="2.25" width="4.5" height="4.5" rx="0.75" />
            <rect x="2.25" y="9.25" width="4.5" height="4.5" rx="0.75" />
            <rect x="9.25" y="9.25" width="4.5" height="4.5" rx="0.75" />
          </svg>
        ) : (
          <>
            <span className="truncate">{selectedJob ? `Run ${selectedRunNumber}` : 'Previous runs'}</span>
            <DisclosureChevron expanded={isOpen} flush />
          </>
        )}
      </Button>

      {isOpen ? (
        <div role="menu" aria-label="Run menu" className={`absolute top-full z-40 mt-2 w-80 overflow-hidden rounded-xl border border-border bg-surface ${align === 'right' ? 'right-0' : 'left-0'}`}>
          {onNewRun ? (
            <div className="border-b border-border p-1.5">
              <Button
                variant="primary"
                size="sm"
                role="menuitem"
                className="w-full justify-center"
                onClick={() => {
                  setIsOpen(false)
                  onNewRun()
                }}
              >
                New run
              </Button>
            </div>
          ) : null}
          {jobs.length > 0 ? (
            <div className="border-b border-border px-3 py-2">
              <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-content-muted">Run history</p>
            </div>
          ) : null}
          <div className="max-h-80 overflow-y-auto p-1.5">
            {jobs.map((job, index) => {
              const runNumber = jobs.length - index
              return (
              <button
                key={job.job_id}
                type="button"
                role="menuitem"
                onClick={() => {
                  onSelect(job.job_id)
                  setIsOpen(false)
                }}
                className={`flex w-full items-start justify-between gap-3 rounded-lg px-3 py-2.5 text-left transition ${job.job_id === selectedJobId ? 'bg-primary-soft' : 'hover:bg-surface-subtle'}`}
              >
                <span className="min-w-0">
                  <span className="block text-xs font-semibold text-content">Run {runNumber}</span>
                  <span className="mt-0.5 block truncate text-xs text-content-muted">{runLabel(job, runNumber)}</span>
                </span>
                <Badge tone={JOB_TONE[job.status]} className="shrink-0 px-2 text-[10px]">
                  {JOB_LABEL[job.status]}
                </Badge>
              </button>
              )
            })}
            {jobs.length === 0 ? (
              <p className="px-3 py-4 text-center text-xs text-content-muted">No previous runs yet.</p>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  )
}
