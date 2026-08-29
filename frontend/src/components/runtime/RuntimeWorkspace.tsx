import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useRuntimeWorkspace } from '@/hooks/useRuntimeWorkspace'
import { AgentInspector } from './AgentInspector'
import { ResearchHeader } from './ResearchHeader'
import { RuntimeStartScreen } from './RuntimeStartScreen'
import { RuntimeStateScreen } from './RuntimeStateScreen'
import { WorkflowPanel } from './WorkflowPanel'

export function RuntimeWorkspace() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const selectedJobId = id
  const [agentSelection, setAgentSelection] = useState<{ jobId?: string; agentId: string }>({
    agentId: 'orchestrator',
  })
  const runtime = useRuntimeWorkspace(selectedJobId)

  const selectRun = (jobId: string) => navigate(`/runs/${jobId}`)
  const newRun = () => navigate('/')
  const goHome = () => navigate('/')

  const submit = async (question: string) => {
    const job = await runtime.submit(question)
    if (job) navigate(`/runs/${job.job_id}`)
  }

  if (!selectedJobId) {
    return (
      <RuntimeStartScreen
        jobs={runtime.jobs}
        isSubmitting={runtime.isSubmitting}
        error={runtime.submissionError ?? runtime.jobsError?.message ?? null}
        onSubmit={submit}
        onSelectRun={selectRun}
        onHome={goHome}
      />
    )
  }

  if (runtime.isLoadingJob && !runtime.workflow) {
    return (
      <RuntimeStateScreen state="loading" onHome={goHome} onNewRun={newRun} />
    )
  }

  if (!runtime.workflow) {
    return (
      <RuntimeStateScreen
        state="unavailable"
        message={runtime.jobError?.message}
        onHome={goHome}
        onNewRun={newRun}
      />
    )
  }

  const effectiveAgentId = agentSelection.jobId === runtime.workflow.id
    ? agentSelection.agentId
    : runtime.workflow.rootAgentId
  const selectedAgent = runtime.workflow.agents.find((agent) => agent.id === effectiveAgentId)
    ?? runtime.workflow.agents.find((agent) => agent.id === runtime.workflow!.rootAgentId)!

  return (
    <main className="flex h-screen min-h-0 flex-col overflow-hidden bg-canvas text-content">
      <ResearchHeader status={runtime.workflow.status} onHome={goHome} onNewRun={newRun} />
      <section className="shrink-0 border-b border-border bg-surface px-6 py-3.5">
        <p className="text-[10px] font-semibold uppercase tracking-[0.15em] text-primary">Research question</p>
        <p className="mt-1 max-w-5xl text-sm font-medium leading-6 text-content-secondary">{runtime.workflow.question}</p>
      </section>
      <div className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto lg:grid-cols-[42%_58%] lg:overflow-hidden">
        <div className="min-h-[30rem] lg:h-full lg:min-h-0 lg:overflow-hidden">
          <WorkflowPanel
            workflow={runtime.workflow}
            jobs={runtime.jobs}
            selectedAgentId={selectedAgent.id}
            onSelectAgent={(agentId) => setAgentSelection({ jobId: runtime.workflow!.id, agentId })}
            onSelectRun={selectRun}
          />
        </div>
        <div className="min-h-[30rem] lg:h-full lg:min-h-0 lg:overflow-hidden">
          <AgentInspector workflow={runtime.workflow} agent={selectedAgent} />
        </div>
      </div>
    </main>
  )
}
