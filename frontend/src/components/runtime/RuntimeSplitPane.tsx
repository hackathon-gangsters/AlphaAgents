import { useCallback, useRef, useState } from 'react'
import type {
  CSSProperties,
  KeyboardEvent,
  PointerEvent,
  ReactNode,
} from 'react'

const DEFAULT_WORKFLOW_WIDTH = 42
const MIN_WORKFLOW_WIDTH = 26
const MAX_WORKFLOW_WIDTH = 68
const MIN_PANE_WIDTH_PX = 288
const DIVIDER_WIDTH_PX = 12

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(Math.max(value, minimum), maximum)
}

interface RuntimeSplitPaneProps {
  workflowPane: ReactNode
  detailPane: ReactNode
}

type SplitPaneStyle = CSSProperties & {
  '--workflow-pane-width': string
}

export function RuntimeSplitPane({ workflowPane, detailPane }: RuntimeSplitPaneProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [workflowWidth, setWorkflowWidth] = useState(DEFAULT_WORKFLOW_WIDTH)
  const [isResizing, setIsResizing] = useState(false)

  const resizeFromPointer = useCallback((clientX: number) => {
    const bounds = containerRef.current?.getBoundingClientRect()
    if (!bounds || bounds.width <= 0) return

    const minimum = Math.max(MIN_WORKFLOW_WIDTH, (MIN_PANE_WIDTH_PX / bounds.width) * 100)
    const maximum = Math.min(
      MAX_WORKFLOW_WIDTH,
      100 - minimum - (DIVIDER_WIDTH_PX / bounds.width) * 100,
    )
    const nextWidth = ((clientX - bounds.left) / bounds.width) * 100
    setWorkflowWidth(clamp(nextWidth, minimum, maximum))
  }, [])

  const startResize = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    setIsResizing(true)
    resizeFromPointer(event.clientX)
  }

  const continueResize = (event: PointerEvent<HTMLDivElement>) => {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
    resizeFromPointer(event.clientX)
  }

  const finishResize = (event: PointerEvent<HTMLDivElement>) => {
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
    setIsResizing(false)
  }

  const resizeWithKeyboard = (event: KeyboardEvent<HTMLDivElement>) => {
    let nextWidth: number | undefined
    if (event.key === 'ArrowLeft') nextWidth = workflowWidth - 2
    if (event.key === 'ArrowRight') nextWidth = workflowWidth + 2
    if (event.key === 'Home') nextWidth = MIN_WORKFLOW_WIDTH
    if (event.key === 'End') nextWidth = MAX_WORKFLOW_WIDTH
    if (nextWidth === undefined) return

    event.preventDefault()
    setWorkflowWidth(clamp(nextWidth, MIN_WORKFLOW_WIDTH, MAX_WORKFLOW_WIDTH))
  }

  const style: SplitPaneStyle = {
    '--workflow-pane-width': `${workflowWidth}%`,
  }

  return (
    <div
      ref={containerRef}
      style={style}
      className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden"
    >
      <div className="min-h-[30rem] lg:h-full lg:min-h-0 lg:w-[var(--workflow-pane-width)] lg:min-w-72 lg:shrink-0 lg:overflow-hidden">
        {workflowPane}
      </div>

      <div
        role="separator"
        aria-label="Resize Live Workflow and report panels"
        aria-orientation="vertical"
        aria-valuemin={MIN_WORKFLOW_WIDTH}
        aria-valuemax={MAX_WORKFLOW_WIDTH}
        aria-valuenow={Math.round(workflowWidth)}
        aria-valuetext={`${Math.round(workflowWidth)}% Live Workflow width`}
        tabIndex={0}
        title="Drag to resize · Double-click to reset"
        onPointerDown={startResize}
        onPointerMove={continueResize}
        onPointerUp={finishResize}
        onPointerCancel={finishResize}
        onLostPointerCapture={() => setIsResizing(false)}
        onDoubleClick={() => setWorkflowWidth(DEFAULT_WORKFLOW_WIDTH)}
        onKeyDown={resizeWithKeyboard}
        className={`group relative hidden w-3 shrink-0 touch-none select-none items-center justify-center border-x border-border outline-none transition-colors lg:flex ${isResizing ? 'cursor-col-resize bg-primary-soft' : 'cursor-col-resize bg-canvas hover:bg-primary-soft/70 focus-visible:bg-primary-soft'}`}
      >
        <span className={`flex h-14 w-2 items-center justify-center rounded-full border bg-surface shadow-sm transition-colors ${isResizing ? 'border-primary-border text-primary' : 'border-border-strong text-content-subtle group-hover:border-primary-border group-hover:text-primary group-focus-visible:border-primary-border group-focus-visible:text-primary'}`}>
          <svg aria-hidden="true" viewBox="0 0 8 24" className="h-6 w-2" fill="none">
            <path d="M2.5 5v14M5.5 5v14" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
          </svg>
        </span>
      </div>

      <div className="min-h-[30rem] lg:h-full lg:min-h-0 lg:min-w-72 lg:flex-1 lg:overflow-hidden">
        {detailPane}
      </div>
    </div>
  )
}
