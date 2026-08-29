import type { JobResultEnvelope, JobStatus, RuntimeJob, TraceEvent } from '@/api/runtimeTypes'
import type {
  RuntimeWorkflowViewModel,
  WorkflowActivity,
  WorkflowAgent,
  WorkflowStatus,
} from '@/api/runtimeWorkflowTypes'

const ROOT_AGENT_ID = 'orchestrator'

function workflowStatus(status: JobStatus): WorkflowStatus {
  if (status === 'queued') return 'pending'
  if (status === 'running') return 'running'
  if (status === 'succeeded') return 'completed'
  return 'failed'
}

function humanizeName(value: string): string {
  return value
    .replace(/^ask_/, '')
    .replace(/_subagent$/, '')
    .split('_')
    .filter(Boolean)
    .map((part) => `${part[0]?.toUpperCase() ?? ''}${part.slice(1)}`)
    .join(' ')
}

function agentNameFromEvent(event: TraceEvent, fallbackIndex: number): string {
  const directName = event.name?.replace(/^ask_/, '')
  if (directName && directName !== 'start_subagent') return directName

  const embeddedName = event.text?.match(/["']name["']\s*:\s*["']([^"']+)["']/)?.[1]
  return embeddedName ?? `agent_${fallbackIndex}`
}

function makeActivity(event: TraceEvent, index: number, startedAt: number): WorkflowActivity | null {
  if (event.kind === 'thought' || event.kind === 'done') return null

  return {
    id: `${event.kind}_${event.ts}_${index}`,
    kind: event.kind,
    name: event.name,
    text: event.text,
    ts: event.ts,
    elapsedSeconds: Math.max(event.ts - startedAt, 0),
  }
}

function duration(startedAt: number, completedAt?: number): number | undefined {
  if (!completedAt) return undefined
  return Math.max(completedAt - startedAt, 0)
}

function resultText(result: JobResultEnvelope | null): string | null {
  if (result === null) return null
  if (result.kind === 'analyst_text') return result.payload.text
  if (result.kind === 'validation_run') {
    return `Validation run completed: ${result.payload.verdict.outcome}.`
  }
  if (result.kind === 'analyst_bundle') {
    return `Analyst team completed: ${result.payload.analyst_reports.length} report(s), ${result.payload.evidence.length} finding(s).`
  }
  return `Research campaign completed: ${result.payload.outcome}.`
}

export function mapRuntimeJobToWorkflow(
  job: RuntimeJob,
  trace: TraceEvent[],
): RuntimeWorkflowViewModel {
  const orderedTrace = [...trace].sort((left, right) => left.ts - right.ts)
  const jobStatus = workflowStatus(job.status)
  const rootCompletedAt = jobStatus === 'completed' || jobStatus === 'failed'
    ? job.updated_at
    : undefined
  const result = resultText(job.result)

  const root: WorkflowAgent = {
    id: ROOT_AGENT_ID,
    name: ROOT_AGENT_ID,
    displayName: 'Orchestrator',
    kind: 'orchestrator',
    status: jobStatus,
    summary: result ?? job.error,
    startedAt: job.created_at,
    completedAt: rootCompletedAt,
    durationSeconds: duration(job.created_at, rootCompletedAt),
    activities: [],
    tools: [],
  }

  const agents = new Map<string, WorkflowAgent>([[root.id, root]])
  const activeAgents: string[] = []

  const ensureAgent = (name: string, startedAt: number): WorkflowAgent => {
    const id = name.replace(/^ask_/, '')
    const existing = agents.get(id)
    if (existing) return existing

    const agent: WorkflowAgent = {
      id,
      name: id,
      displayName: humanizeName(id),
      kind: 'agent',
      parentId: ROOT_AGENT_ID,
      status: 'running',
      summary: null,
      startedAt,
      activities: [],
      tools: [],
    }
    agents.set(id, agent)
    return agent
  }

  orderedTrace.forEach((event, index) => {
    const activity = makeActivity(event, index, job.created_at)
    if (activity) root.activities.push(activity)

    if (event.kind === 'subagent_start') {
      const name = agentNameFromEvent(event, agents.size)
      const agent = ensureAgent(name, event.ts)
      agent.status = 'running'
      if (activity) agent.activities.push(activity)
      activeAgents.push(agent.id)
      return
    }

    if (event.kind === 'subagent_end') {
      const directName = event.name?.replace(/^ask_/, '')
      const namedAgent = directName && agents.has(directName) ? directName : undefined
      const agentId = namedAgent ?? activeAgents.at(-1)
      if (!agentId) return

      const agent = agents.get(agentId)
      if (!agent) return
      agent.status = 'completed'
      agent.summary = event.text
      agent.completedAt = event.ts
      agent.durationSeconds = duration(agent.startedAt, event.ts)
      if (activity) agent.activities.push(activity)
      const stackIndex = activeAgents.lastIndexOf(agentId)
      if (stackIndex >= 0) activeAgents.splice(stackIndex, 1)
      return
    }

    const eventActor = event.actor && event.actor !== ROOT_AGENT_ID
      ? event.actor.replace(/^ask_/, '')
      : undefined
    const targetId = eventActor ?? activeAgents.at(-1) ?? ROOT_AGENT_ID
    const target = targetId === ROOT_AGENT_ID
      ? root
      : ensureAgent(targetId, event.ts)

    if (target !== root && activity) target.activities.push(activity)

    if (event.kind === 'tool_call') {
      target.tools.push({
        id: `tool_${event.ts}_${index}`,
        name: event.name ?? 'tool',
        input: event.text,
        result: null,
        status: 'running',
        startedAt: event.ts,
      })
      return
    }

    if (event.kind === 'tool_result') {
      const matchingTool = [...target.tools]
        .reverse()
        .find((tool) => tool.status === 'running' && (!event.name || tool.name === event.name))
        ?? [...target.tools].reverse().find((tool) => tool.status === 'running')

      if (matchingTool) {
        matchingTool.status = 'completed'
        matchingTool.result = event.text
        matchingTool.completedAt = event.ts
      }
    }
  })

  if (jobStatus === 'failed') {
    for (const agent of agents.values()) {
      if (agent.status === 'running') agent.status = 'failed'
    }
  }

  return {
    id: job.job_id,
    question: job.spec.message,
    status: jobStatus,
    createdAt: job.created_at,
    updatedAt: job.updated_at,
    result,
    error: job.error,
    rootAgentId: ROOT_AGENT_ID,
    agents: [...agents.values()],
  }
}
