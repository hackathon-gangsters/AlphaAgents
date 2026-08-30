import type { ReactNode } from 'react'

interface RuntimeSplitPaneProps {
  workflowPane: ReactNode
  detailPane: ReactNode
}

export function RuntimeSplitPane({ workflowPane, detailPane }: RuntimeSplitPaneProps) {
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
      <div className="min-h-[30rem] lg:h-full lg:min-h-0 lg:w-1/2 lg:min-w-72 lg:overflow-hidden lg:border-r lg:border-border">
        {workflowPane}
      </div>

      <div className="min-h-[30rem] lg:h-full lg:min-h-0 lg:w-1/2 lg:min-w-72 lg:overflow-hidden">
        {detailPane}
      </div>
    </div>
  )
}
