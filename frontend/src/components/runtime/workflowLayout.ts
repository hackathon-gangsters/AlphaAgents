export const WORKFLOW_NODE_WIDTH = 190
export const WORKFLOW_NODE_GAP = 12
export const WORKFLOW_ROUTE_HEIGHT = 64

export interface WorkflowFanoutLayout {
  graphWidth: number
  routeForIndex: (index: number) => string
}

/**
 * Layout for the current one-level orchestrator fan-out. The width grows
 * linearly and is intentionally consumed inside a horizontal scroll region.
 */
export function createWorkflowFanoutLayout(childCount: number): WorkflowFanoutLayout {
  const graphWidth = Math.max(
    childCount * WORKFLOW_NODE_WIDTH + Math.max(childCount - 1, 0) * WORKFLOW_NODE_GAP,
    320,
  )
  const rootX = graphWidth / 2

  return {
    graphWidth,
    routeForIndex: (index: number) => {
      const childX = index * (WORKFLOW_NODE_WIDTH + WORKFLOW_NODE_GAP) + WORKFLOW_NODE_WIDTH / 2
      return `M ${rootX} 0 C ${rootX} 25, ${childX} 27, ${childX} ${WORKFLOW_ROUTE_HEIGHT}`
    },
  }
}
