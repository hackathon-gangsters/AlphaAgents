export const WORKFLOW_NODE_WIDTH = 190
export const WORKFLOW_PRIMARY_NODE_WIDTH = 320
export const WORKFLOW_NODE_GAP = 12
export const WORKFLOW_GRAPH_PADDING = 16
export const WORKFLOW_ROUTE_HEIGHT = 64
export const WORKFLOW_GRAPH_MIN_WIDTH = WORKFLOW_PRIMARY_NODE_WIDTH + WORKFLOW_GRAPH_PADDING * 2

export interface WorkflowFanoutLayout {
  graphWidth: number
  routeForIndex: (index: number) => string
  convergeRouteForIndex: (index: number) => string
}

export function workflowGraphWidth(fanoutChildCounts: number[]): number {
  return Math.max(
    WORKFLOW_GRAPH_MIN_WIDTH,
    ...fanoutChildCounts.map((childCount) => (
      childCount * WORKFLOW_NODE_WIDTH
        + Math.max(childCount - 1, 0) * WORKFLOW_NODE_GAP
        + WORKFLOW_GRAPH_PADDING * 2
    )),
  )
}

/**
 * Builds the routes for a row of peer nodes. Both the fan-out and convergence
 * share the same centre point so a team reads as one connected stage without
 * needing a parent-card container.
 */
export function createWorkflowFanoutLayout(
  childCount: number,
  graphWidth = workflowGraphWidth([childCount]),
): WorkflowFanoutLayout {
  const rowWidth = childCount * WORKFLOW_NODE_WIDTH
    + Math.max(childCount - 1, 0) * WORKFLOW_NODE_GAP
  const rootX = graphWidth / 2
  const rowOffset = (graphWidth - rowWidth) / 2

  const childCenter = (index: number) => (
    rowOffset
      + index * (WORKFLOW_NODE_WIDTH + WORKFLOW_NODE_GAP)
      + WORKFLOW_NODE_WIDTH / 2
  )

  return {
    graphWidth,
    routeForIndex: (index: number) => {
      const childX = childCenter(index)
      return `M ${rootX} 0 C ${rootX} 25, ${childX} 27, ${childX} ${WORKFLOW_ROUTE_HEIGHT}`
    },
    convergeRouteForIndex: (index: number) => {
      const childX = childCenter(index)
      return `M ${childX} 0 C ${childX} 37, ${rootX} 39, ${rootX} ${WORKFLOW_ROUTE_HEIGHT}`
    },
  }
}
