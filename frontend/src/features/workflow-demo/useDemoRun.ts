import { useCallback, useEffect, useReducer, useRef, useState } from 'react'

import { createInitialRunState, DEMO_EVENTS } from '@/features/workflow-demo/demoScenario'
import type { DemoRunPhase, NodeRunState, WorkflowEvent } from '@/features/workflow-demo/types'

interface RunState {
  nodes: Record<string, NodeRunState>
}

type RunAction =
  | { type: 'event'; event: WorkflowEvent }
  | { type: 'reset' }

function runReducer(state: RunState, action: RunAction): RunState {
  if (action.type === 'reset') return { nodes: createInitialRunState() }

  const event = action.event
  const current = state.nodes[event.actorId]
  if (!current) return state

  const node: NodeRunState = {
    ...current,
    events: [...current.events, event],
    tools: [...current.tools],
    warnings: [...current.warnings],
  }

  if (event.kind === 'stage_start') {
    node.status = 'running'
    node.startedAtMs ??= event.atMs
  }
  if (event.kind === 'stage_complete') {
    node.status = 'completed'
    node.startedAtMs ??= event.atMs
    node.completedAtMs = event.atMs
  }
  if (event.kind === 'stage_failed') {
    node.status = 'failed'
    node.startedAtMs ??= event.atMs
    node.completedAtMs = event.atMs
  }
  if (event.kind === 'warning') node.warnings.push(event.text)

  if (event.kind === 'tool_call' && event.name && event.toolCallId) {
    node.tools.push({
      id: event.toolCallId,
      name: event.name,
      input: event.text,
      status: 'running',
    })
  }
  if (event.kind === 'tool_result' && event.toolCallId) {
    const index = node.tools.findIndex((tool) => tool.id === event.toolCallId)
    if (index >= 0) {
      node.tools[index] = {
        ...node.tools[index],
        result: event.text,
        status: 'completed',
      }
    }
  }

  return { nodes: { ...state.nodes, [event.actorId]: node } }
}

export function useDemoRun() {
  const [phase, setPhase] = useState<DemoRunPhase>('landing')
  const [runKey, setRunKey] = useState(0)
  const [state, dispatch] = useReducer(runReducer, undefined, () => ({ nodes: createInitialRunState() }))
  const [selectedNodeId, setSelectedNodeId] = useState<string>('research_planner')
  const selectionLockedRef = useRef(false)

  const begin = useCallback(() => {
    selectionLockedRef.current = false
    dispatch({ type: 'reset' })
    setSelectedNodeId('research_planner')
    setPhase('running')
    setRunKey((value) => value + 1)
  }, [])

  const replay = useCallback(() => {
    begin()
  }, [begin])

  const selectNode = useCallback((nodeId: string) => {
    selectionLockedRef.current = true
    setSelectedNodeId(nodeId)
  }, [])

  useEffect(() => {
    if (phase !== 'running') return undefined

    const timers = DEMO_EVENTS.map((event, index) =>
      window.setTimeout(() => {
        dispatch({ type: 'event', event })
        if (!selectionLockedRef.current && event.kind === 'stage_start') {
          setSelectedNodeId(event.actorId)
        }
        if (index === DEMO_EVENTS.length - 1) {
          setPhase('completed')
          if (!selectionLockedRef.current) setSelectedNodeId('campaign_result')
        }
      }, event.atMs),
    )

    return () => timers.forEach((timer) => window.clearTimeout(timer))
  }, [phase, runKey])

  return {
    phase,
    nodeStates: state.nodes,
    selectedNodeId,
    begin,
    replay,
    selectNode,
  }
}
