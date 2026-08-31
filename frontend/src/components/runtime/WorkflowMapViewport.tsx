import {
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'

const MIN_SCALE = 0.65
const MAX_SCALE = 1.5
const SCALE_STEP = 0.1
const MAP_PADDING = 32
const WHEEL_ZOOM_SENSITIVITY = 0.0025
const MAX_WHEEL_DELTA = 40

interface WorkflowMapViewportProps {
  graphWidth: number
  children: ReactNode
}

interface DragState {
  pointerId: number
  clientX: number
  clientY: number
  scrollLeft: number
  scrollTop: number
}

function clampScale(value: number): number {
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, value))
}

export function WorkflowMapViewport({ graphWidth, children }: WorkflowMapViewportProps) {
  const viewportRef = useRef<HTMLDivElement>(null)
  const contentRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<DragState | null>(null)
  const initializedRef = useRef(false)
  const scaleRef = useRef(1)
  const [scale, setScale] = useState(1)
  const [contentHeight, setContentHeight] = useState(1)
  const [viewportWidth, setViewportWidth] = useState(0)
  const [isPanning, setIsPanning] = useState(false)

  const fitScale = useCallback(() => {
    const viewport = viewportRef.current
    if (!viewport) return 1
    return clampScale(Math.min(1, (viewport.clientWidth - MAP_PADDING) / graphWidth))
  }, [graphWidth])

  const updateScale = useCallback((nextScale: number, clientX?: number, clientY?: number) => {
    const viewport = viewportRef.current
    if (!viewport) return

    const previousScale = scaleRef.current
    const normalizedScale = clampScale(nextScale)
    if (normalizedScale === previousScale) return

    const rect = viewport.getBoundingClientRect()
    const anchorX = clientX === undefined ? viewport.clientWidth / 2 : clientX - rect.left
    const anchorY = clientY === undefined ? viewport.clientHeight / 2 : clientY - rect.top
    const ratio = normalizedScale / previousScale

    scaleRef.current = normalizedScale
    setScale(normalizedScale)
    requestAnimationFrame(() => {
      viewport.scrollLeft = Math.max((viewport.scrollLeft + anchorX) * ratio - anchorX, 0)
      viewport.scrollTop = Math.max((viewport.scrollTop + anchorY) * ratio - anchorY, 0)
    })
  }, [])

  const fitToWidth = useCallback(() => {
    const viewport = viewportRef.current
    if (!viewport) return

    const nextScale = fitScale()
    scaleRef.current = nextScale
    setScale(nextScale)
    requestAnimationFrame(() => {
      viewport.scrollLeft = Math.max((graphWidth * nextScale - viewport.clientWidth) / 2, 0)
      viewport.scrollTop = 0
    })
  }, [fitScale, graphWidth])

  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport) return

    const onWheel = (event: globalThis.WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return

      event.preventDefault()
      const pixelDelta = event.deltaMode === globalThis.WheelEvent.DOM_DELTA_LINE
        ? event.deltaY * 16
        : event.deltaMode === globalThis.WheelEvent.DOM_DELTA_PAGE
          ? event.deltaY * viewport.clientHeight
          : event.deltaY
      const boundedDelta = Math.max(-MAX_WHEEL_DELTA, Math.min(MAX_WHEEL_DELTA, pixelDelta))
      const zoomFactor = Math.exp(-boundedDelta * WHEEL_ZOOM_SENSITIVITY)
      updateScale(scaleRef.current * zoomFactor, event.clientX, event.clientY)
    }

    viewport.addEventListener('wheel', onWheel, { passive: false })
    return () => viewport.removeEventListener('wheel', onWheel)
  }, [updateScale])

  useLayoutEffect(() => {
    const content = contentRef.current
    if (!content) return

    const updateHeight = () => setContentHeight(Math.max(content.offsetHeight, 1))
    updateHeight()
    const observer = new ResizeObserver(updateHeight)
    observer.observe(content)
    return () => observer.disconnect()
  }, [children])

  useLayoutEffect(() => {
    const viewport = viewportRef.current
    if (!viewport) return

    const initialize = () => {
      setViewportWidth(viewport.clientWidth)
      if (initializedRef.current || viewport.clientWidth === 0) return
      initializedRef.current = true
      fitToWidth()
    }

    initialize()
    const observer = new ResizeObserver(initialize)
    observer.observe(viewport)
    return () => observer.disconnect()
  }, [fitToWidth])

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 || event.target instanceof Element && event.target.closest('button, a, input, textarea, select')) {
      return
    }

    const viewport = viewportRef.current
    if (!viewport) return
    dragRef.current = {
      pointerId: event.pointerId,
      clientX: event.clientX,
      clientY: event.clientY,
      scrollLeft: viewport.scrollLeft,
      scrollTop: viewport.scrollTop,
    }
    viewport.setPointerCapture(event.pointerId)
    setIsPanning(true)
  }

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current
    const viewport = viewportRef.current
    if (!drag || drag.pointerId !== event.pointerId || !viewport) return

    viewport.scrollLeft = drag.scrollLeft - (event.clientX - drag.clientX)
    viewport.scrollTop = drag.scrollTop - (event.clientY - drag.clientY)
  }

  const endPan = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (dragRef.current?.pointerId !== event.pointerId) return
    dragRef.current = null
    setIsPanning(false)
  }

  const scaledGraphWidth = graphWidth * scale
  const surfaceWidth = Math.max(scaledGraphWidth, viewportWidth)
  const graphOffsetX = Math.max((viewportWidth - scaledGraphWidth) / 2, 0)

  return (
    <div className="relative h-full min-h-[32rem] overflow-hidden bg-surface-subtle/35">
      <div
        ref={viewportRef}
        className={`h-full overflow-auto overscroll-contain ${isPanning ? 'cursor-grabbing select-none' : 'cursor-grab'}`}
        aria-label="Workflow map. Drag empty space to pan. Use pinch or Control-plus-wheel to zoom."
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endPan}
        onPointerCancel={endPan}
      >
        <div className="relative" style={{ width: surfaceWidth, height: contentHeight * scale }}>
          <div
            ref={contentRef}
            className="absolute top-0 origin-top-left py-4"
            style={{ left: graphOffsetX, width: graphWidth, transform: `scale(${scale})` }}
          >
            {children}
          </div>
        </div>
      </div>

      <div className="absolute bottom-3 right-3 z-20 flex items-center overflow-hidden rounded-lg border border-border bg-surface shadow-card">
        <button
          type="button"
          className="px-2.5 py-2 text-sm text-content-secondary transition hover:bg-surface-subtle hover:text-content disabled:cursor-not-allowed disabled:opacity-40"
          aria-label="Zoom out"
          disabled={scale <= MIN_SCALE}
          onClick={() => updateScale(scale - SCALE_STEP)}
        >
          −
        </button>
        <button
          type="button"
          className="border-x border-border px-2.5 py-2 text-[11px] font-medium tabular-nums text-content-secondary transition hover:bg-surface-subtle hover:text-content"
          aria-label="Reset zoom to 100 percent"
          onClick={() => updateScale(1)}
        >
          {Math.round(scale * 100)}%
        </button>
        <button
          type="button"
          className="px-2.5 py-2 text-sm text-content-secondary transition hover:bg-surface-subtle hover:text-content disabled:cursor-not-allowed disabled:opacity-40"
          aria-label="Zoom in"
          disabled={scale >= MAX_SCALE}
          onClick={() => updateScale(scale + SCALE_STEP)}
        >
          +
        </button>
        <button
          type="button"
          className="border-l border-border px-2.5 py-2 text-[11px] font-medium text-content-secondary transition hover:bg-surface-subtle hover:text-content"
          aria-label="Fit workflow map to width"
          onClick={fitToWidth}
        >
          Fit
        </button>
      </div>
    </div>
  )
}
