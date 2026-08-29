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
}

function runLabel(job: RuntimeJob, runNumber: number): string {
  const question = job.spec.message.trim()
  return question || `Run ${runNumber}`
}

export function RunSelector({ jobs, selectedJobId, onSelect, align = 'left' }: RunSelectorProps) {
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

  if (jobs.length === 0) return null

  return (
    <div ref={containerRef} className="relative">
      <Button
        variant="secondary"
        size="sm"
        aria-expanded={isOpen}
        onClick={() => setIsOpen((open) => !open)}
        className="group max-w-56 justify-between gap-2"
      >
        <span className="truncate">{selectedJob ? `Run ${selectedRunNumber}` : 'Previous runs'}</span>
        <DisclosureChevron expanded={isOpen} flush />
      </Button>

      {isOpen ? (
        <div className={`absolute top-full z-40 mt-2 w-80 overflow-hidden rounded-xl border border-border bg-surface shadow-popover ${align === 'right' ? 'right-0' : 'left-0'}`}>
          <div className="border-b border-border px-3 py-2">
            <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-content-muted">Run history</p>
          </div>
          <div className="max-h-80 overflow-y-auto p-1.5">
            {jobs.map((job, index) => {
              const runNumber = jobs.length - index
              return (
              <button
                key={job.job_id}
                type="button"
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
          </div>
        </div>
      ) : null}
    </div>
  )
}
