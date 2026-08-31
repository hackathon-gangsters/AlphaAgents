import type {
  AnalystEvidenceRecord,
  AnalystOutput,
  JobResultEnvelope,
  JobStatus,
  ResearchCampaignResult,
  ResearchTeamInput,
  RuntimeJob,
  RuntimeStageArtifactEnvelope,
  RuntimeStageArtifactKind,
  TraceEvent,
  ValidationRunResult,
} from '@/api/runtimeTypes'
import {
  ANALYST_SPECIALIST_DEFINITIONS,
  createValidationStageDefinitions,
  createWorkflowAgent,
  humanizeWorkflowName,
  initialStageDefinitions,
  RESEARCH_STAGE_ALIASES,
  ROOT_AGENT_ID,
  VALIDATION_STAGE_ALIASES,
} from '@/api/runtimeWorkflowTopology'
import type {
  RuntimeWorkflowViewModel,
  WorkflowActivity,
  WorkflowAgent,
  WorkflowEvidenceRecord,
  WorkflowEvidenceStatus,
  WorkflowStageArtifact,
  WorkflowStatus,
} from '@/api/runtimeWorkflowTypes'

const ANALYST_REPORT_STAGES: Record<string, string> = {
  news: 'news_analyst',
  news_analyst: 'news_analyst',
  sentiment: 'sentiment_analyst',
  sentiment_analyst: 'sentiment_analyst',
  fundamental: 'fundamental_analyst',
  fundamental_analyst: 'fundamental_analyst',
  market: 'market_analyst',
  market_analyst: 'market_analyst',
  market_research: 'market_analyst',
  macro: 'macro_analyst',
  macro_analyst: 'macro_analyst',
}

const ANALYST_TOOL_STAGES: Record<string, string> = {
  get_news: 'news_analyst',
  get_global_news: 'news_analyst',
  search_news: 'news_analyst',
  get_stocktwits_messages: 'sentiment_analyst',
  get_reddit_posts: 'sentiment_analyst',
  get_sentiment_metrics: 'sentiment_analyst',
  get_company_overview: 'fundamental_analyst',
  get_income_statement: 'fundamental_analyst',
  get_balance_sheet: 'fundamental_analyst',
  get_cash_flow: 'fundamental_analyst',
  get_derived_fundamentals: 'fundamental_analyst',
  get_market_snapshot: 'market_analyst',
  calculate_market_metrics: 'market_analyst',
  get_economic_series: 'macro_analyst',
  search_macro_series: 'macro_analyst',
  get_macro_releases: 'macro_analyst',
  get_derived_macro_measures: 'macro_analyst',
}

const VALIDATION_TOOL_ROLES: Record<string, 'performance' | 'risk' | 'robustness'> = {
  calculate_attribution: 'performance',
  calculate_rolling_performance: 'performance',
  calculate_concentration: 'performance',
  calculate_drawdown_episodes: 'risk',
  calculate_tail_metrics: 'risk',
  calculate_worst_periods: 'risk',
  compare_parameter_variants: 'robustness',
  compare_subperiods: 'robustness',
  compare_execution_assumptions: 'robustness',
  summarize_liquidity_costs: 'robustness',
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

// Returns balanced top-level `{...}` substrings, tolerating surrounding prose.
// Keeping every object lets callers prefer a report that follows a schema.
function extractJsonObjects(text: string): string[] {
  const objects: string[] = []
  let start: number | null = null
  let depth = 0
  let inString = false
  let escape = false
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i]
    if (depth === 0 && ch !== '{') continue
    if (inString) {
      if (escape) escape = false
      else if (ch === '\\') escape = true
      else if (ch === '"') inString = false
      continue
    }
    if (ch === '"') inString = true
    else if (ch === '{') {
      if (depth === 0) start = i
      depth += 1
    }
    else if (ch === '}') {
      depth -= 1
      if (depth === 0 && start !== null) {
        objects.push(text.slice(start, i + 1))
        start = null
      }
    }
  }
  return objects
}

function parseStructuredRecord(text: string): Record<string, unknown> | null {
  const unfenced = text.trim()
    .replace(/^<answer>\s*/i, '')
    .replace(/\s*<\/answer>$/i, '')
    .replace(/^```(?:json)?\s*/i, '')
    .replace(/\s*```$/, '')

  let value: unknown
  try {
    value = JSON.parse(unfenced)
  } catch {
    value = null
    const candidates = extractJsonObjects(unfenced)
    for (let index = candidates.length - 1; index >= 0; index -= 1) {
      try {
        value = JSON.parse(candidates[index])
        break
      } catch {
        // Continue looking for an earlier complete object.
      }
    }
  }

  return isRecord(value) ? value : null
}

function parseAnalystReport(text: string): AnalystOutput | null {
  const value = parseStructuredRecord(text)

  if (!value || typeof value.analyst !== 'string') return null
  // A model sometimes omits an empty findings/limitations key entirely; treat
  // that as [] (matching the backend's Pydantic default) rather than
  // rejecting the whole report and falling back to raw-text display.
  if (value.findings !== undefined && !Array.isArray(value.findings)) return null
  if (value.limitations !== undefined && !Array.isArray(value.limitations)) return null

  const findings = (value.findings ?? []).flatMap((finding) => {
    if (!isRecord(finding) || typeof finding.claim !== 'string') return []
    return [{
      evidence_id: typeof finding.evidence_id === 'string' ? finding.evidence_id : 'unlabeled_evidence',
      claim: finding.claim,
    }]
  })
  const limitations = (value.limitations ?? []).filter((item): item is string => typeof item === 'string')

  return { analyst: value.analyst, findings, limitations }
}

function parseResearchHandoffPayload(text: string): ResearchTeamInput | null {
  const value = parseStructuredRecord(text)
  if (!value) return null
  if (typeof value.research_question !== 'string') return null
  if (!Array.isArray(value.analyst_reports) || !Array.isArray(value.evidence)) return null
  return value as unknown as ResearchTeamInput
}

const ARTIFACT_STAGES: Record<RuntimeStageArtifactKind, string[]> = {
  thesis_research_result: ['thesis_researcher'],
  strategy_research_result: ['strategy_researcher', 'strategy_researcher_repair'],
  strategy_preflight_report: ['strategy_preflight'],
  discovery_result: ['discovery_execution'],
  strategy_selection: ['strategy_selector'],
  validation_experiment: ['execution'],
  investigator_report: ['performance_investigator', 'risk_investigator', 'robustness_investigator'],
  validation_verdict: ['verdict'],
  finalist_validation_summary: ['finalist_validation'],
}

function parseStageArtifact(event: TraceEvent): WorkflowStageArtifact | null {
  if (event.kind !== 'artifact' || !event.name || !event.text) return null
  const value = parseStructuredRecord(event.text) as RuntimeStageArtifactEnvelope | null
  if (!value || value.schema_version !== '1' || typeof value.kind !== 'string' || !('payload' in value)) return null
  const kind = value.kind as RuntimeStageArtifactKind
  if (!(kind in ARTIFACT_STAGES) || !ARTIFACT_STAGES[kind].includes(event.name)) return null
  if (!isRecord(value.payload)) return null
  return {
    kind,
    stage: event.name,
    executionId: event.execution_id ?? undefined,
    payload: value.payload as unknown as WorkflowStageArtifact['payload'],
    ts: event.ts,
  }
}

function artifactSummary(artifact: WorkflowStageArtifact): string {
  const payload = artifact.payload as unknown as Record<string, unknown>
  if (artifact.kind === 'thesis_research_result') {
    const theses = Array.isArray(payload.theses) ? payload.theses : []
    return `Produced ${theses.length} evidence-backed ${theses.length === 1 ? 'thesis' : 'theses'}.`
  }
  if (artifact.kind === 'strategy_research_result') {
    const families = Array.isArray(payload.families) ? payload.families : []
    return `Designed ${families.length} strategy ${families.length === 1 ? 'family' : 'families'} for preflight.`
  }
  if (artifact.kind === 'strategy_preflight_report') return `Preflight ${String(payload.outcome ?? 'completed').replaceAll('_', ' ').toLowerCase()}.`
  if (artifact.kind === 'discovery_result') {
    const candidates = Array.isArray(payload.candidates) ? payload.candidates : []
    return `${candidates.length} discovery candidates reported.`
  }
  if (artifact.kind === 'strategy_selection') {
    const selections = Array.isArray(payload.selections) ? payload.selections : []
    return `Selected ${selections.length} validation ${selections.length === 1 ? 'baseline' : 'baselines'}.`
  }
  if (artifact.kind === 'validation_experiment') return `Validation experiment ${String(payload.status ?? 'completed').replaceAll('_', ' ')}.`
  if (artifact.kind === 'investigator_report') {
    const conclusions = Array.isArray(payload.conclusions) ? payload.conclusions : []
    return `Reported ${conclusions.length} evidence-backed ${conclusions.length === 1 ? 'conclusion' : 'conclusions'}.`
  }
  if (artifact.kind === 'validation_verdict') return `${String(payload.outcome ?? 'Validation').replaceAll('_', ' ')} verdict: ${String(payload.reasoning ?? '')}`.trim()
  return `Validation completed: ${String((payload.verdict as Record<string, unknown> | undefined)?.outcome ?? 'result available').replaceAll('_', ' ')}.`
}

function structuredEventSummary(text: string): string {
  const value = parseStructuredRecord(text)
  if (!value) return text

  const selectedAnalysts = Array.isArray(value.selected_analysts)
    ? value.selected_analysts.filter((item): item is string => typeof item === 'string')
    : []
  if (selectedAnalysts.length > 0) {
    const names = selectedAnalysts.map(humanizeWorkflowName).join(', ')
    return `Selected ${selectedAnalysts.length} specialist ${selectedAnalysts.length === 1 ? 'analyst' : 'analysts'}: ${names}.`
  }

  if (Array.isArray(value.theses)) {
    return `Produced ${value.theses.length} evidence-backed research ${value.theses.length === 1 ? 'thesis' : 'theses'}.`
  }
  if (Array.isArray(value.families)) {
    return `Designed ${value.families.length} strategy ${value.families.length === 1 ? 'family' : 'families'} for deterministic preflight.`
  }
  if (Array.isArray(value.selections)) {
    return `Selected ${value.selections.length} discovery ${value.selections.length === 1 ? 'baseline' : 'baselines'} for validation.`
  }
  if (Array.isArray(value.conclusions)) {
    return `Reported ${value.conclusions.length} evidence-backed ${value.conclusions.length === 1 ? 'conclusion' : 'conclusions'}.`
  }
  if (typeof value.outcome === 'string') {
    return `${humanizeWorkflowName(value.outcome)} outcome reported.`
  }
  return 'Structured stage output received.'
}

function selectedAnalystIds(text: string): Set<string> | null {
  const value = parseStructuredRecord(text)
  if (!value || !Array.isArray(value.selected_analysts)) return null

  const selected = value.selected_analysts
    .filter((item): item is string => typeof item === 'string')
    .map((item) => item.replace(/^ask_/, ''))
  return selected.length > 0 ? new Set(selected) : null
}

function analystStage(report: AnalystOutput): string {
  const key = report.analyst
    .trim()
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .replace(/[^a-zA-Z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .toLowerCase()
  return ANALYST_REPORT_STAGES[key]
    ?? `${key.replace(/_research$/, '').replace(/_analyst$/, '')}_analyst`
}

function analystSummary(report: AnalystOutput): string {
  const findingCount = report.findings.length
  if (findingCount > 0) {
    const noun = findingCount === 1 ? 'finding' : 'findings'
    return `${findingCount} ${noun}. ${report.findings[0]?.claim ?? ''}`.trim()
  }
  return 'No relevant information was found by this analyst.'
}

function isSuccessfulNoDataReport(report: AnalystOutput): boolean {
  return report.findings.length === 0 && report.limitations.some((limitation) => (
    limitation.startsWith('No relevant ')
    && limitation.endsWith(' information was found for this request.')
  ))
}

function workflowStatus(status: JobStatus): WorkflowStatus {
  if (status === 'queued') return 'pending'
  if (status === 'running') return 'running'
  if (status === 'succeeded') return 'completed'
  return 'failed'
}

function eventStatus(event: TraceEvent): string {
  return event.text?.split(';', 1)[0]?.trim() ?? ''
}

function eventDetail(event: TraceEvent): string | null {
  const separator = event.text?.indexOf(';') ?? -1
  if (!event.text || separator < 0) return null
  return event.text.slice(separator + 1).trim() || null
}

function agentNameFromEvent(event: TraceEvent, fallbackIndex: number): string {
  const directName = event.name?.replace(/^ask_/, '')
  if (directName && directName !== 'start_subagent') return directName

  const embeddedName = event.text?.match(/["']name["']\s*:\s*["']([^"']+)["']/)?.[1]
  return embeddedName ?? `agent_${fallbackIndex}`
}

function makeActivity(event: TraceEvent, index: number, startedAt: number): WorkflowActivity | null {
  if (
    event.kind === 'thought'
    || event.kind === 'done'
    || event.kind === 'artifact'
    || event.kind === 'diagnostic'
  ) return null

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
    const reportCount = result.payload.analyst_reports.length
    const recordCount = result.payload.evidence.length
    return `Analyst team completed: ${reportCount} ${reportCount === 1 ? 'report' : 'reports'}, ${recordCount} ${recordCount === 1 ? 'supporting record' : 'supporting records'}.`
  }
  return `Research campaign completed: ${result.payload.outcome.replaceAll('_', ' ')}.`
}

function rootDescription(kind: RuntimeJob['spec']['workflow_kind']): string {
  if (kind === 'full') return 'Coordinates the Analyst, Research, and Validation teams from one research question.'
  if (kind === 'research') return 'Coordinates a typed Research campaign through discovery and finalist validation.'
  if (kind === 'validation') return 'Coordinates a frozen validation experiment and its independent investigators.'
  return 'Selects and coordinates the analysts needed for the research request.'
}

function validationSummary(result: ValidationRunResult): string {
  return `${result.verdict.outcome.replaceAll('_', ' ')} — ${result.verdict.reasoning}`
}

function campaignValidation(
  campaign: ResearchCampaignResult,
  executionId?: string,
): ValidationRunResult | undefined {
  if (executionId) {
    return campaign.validations.find((item) => item.hypothesis_id === executionId)?.result
  }
  return campaign.validations.length === 1 ? campaign.validations[0]?.result : undefined
}

function applyValidationSummaries(
  agents: Iterable<WorkflowAgent>,
  resultForAgent: (agent: WorkflowAgent) => ValidationRunResult | undefined,
): void {
  for (const agent of agents) {
    if (agent.team !== 'validation') continue
    const result = resultForAgent(agent)
    if (!result) continue

    if (agent.id.includes('performance') || agent.id.includes('risk') || agent.id.includes('robustness')) {
      const domain = agent.id.includes('performance')
        ? 'performance'
        : agent.id.includes('robustness') ? 'robustness' : 'risk'
      const report = result.investigator_reports.find((item) => item.investigator === domain)
      if (report) agent.summary = report.conclusions.map((item) => item.text).join(' ')
    } else if (agent.id.includes('verdict')) {
      agent.summary = validationSummary(result)
    } else {
      agent.summary = `${result.experiment.status.replaceAll('_', ' ')} · ${result.experiment.experiment_id}`
    }
  }
}

function applyResultSummaries(agents: Map<string, WorkflowAgent>, result: JobResultEnvelope | null): void {
  if (!result) return

  if (result.kind === 'analyst_bundle') {
    for (const report of result.payload.analyst_reports) {
      const agent = agents.get(analystStage(report)) ?? agents.get(report.analyst)
      if (!agent) continue
      agent.analystReport = report
      agent.summary = analystSummary(report)
    }
    return
  }

  if (result.kind === 'validation_run') {
    applyValidationSummaries(agents.values(), () => result.payload)
    return
  }

  if (result.kind !== 'research_campaign') return
  const campaign = result.payload
  const thesisAgent = agents.get('thesis_researcher')
  if (thesisAgent && campaign.theses.length > 0) {
    thesisAgent.summary = campaign.theses.map((thesis) => thesis.claim).join(' ')
  }
  const strategyAgent = agents.get('strategy_researcher')
  if (strategyAgent && campaign.strategy_families.length > 0) {
    strategyAgent.summary = `${campaign.strategy_families.length} strategy ${campaign.strategy_families.length === 1 ? 'family' : 'families'} frozen for discovery.`
  }
  const preflightAgent = agents.get('strategy_preflight')
  if (preflightAgent && campaign.strategy_families.length > 0) {
    preflightAgent.summary = `${campaign.strategy_families.length} strategy ${campaign.strategy_families.length === 1 ? 'family passed' : 'families passed'} deterministic preflight.`
  }
  const discoveryAgent = agents.get('discovery_backtests')
  if (discoveryAgent && campaign.discovery) {
    const completed = campaign.discovery.candidates.filter((candidate) => candidate.status === 'COMPLETED').length
    discoveryAgent.summary = `${completed} of ${campaign.discovery.candidates.length} discovery candidates completed.`
  }
  const selectorAgent = agents.get('strategy_selector')
  if (selectorAgent) {
    const count = campaign.selection?.selections.length ?? 0
    selectorAgent.summary = count > 0
      ? `${count} frozen ${count === 1 ? 'baseline was' : 'baselines were'} selected for validation.`
      : 'No eligible validation baseline was selected.'
  }
  const campaignAgent = agents.get('final_gate')
  if (campaignAgent) campaignAgent.summary = `Campaign outcome: ${campaign.outcome.replaceAll('_', ' ')}.`
  applyValidationSummaries(agents.values(), (agent) => campaignValidation(campaign, agent.executionId))
}

export function workflowEvidence(
  job: RuntimeJob,
  storedEvidence: AnalystEvidenceRecord[],
): WorkflowEvidenceRecord[] {
  const records = new Map<string, WorkflowEvidenceRecord>()

  if (job.result?.kind === 'analyst_bundle') {
    for (const evidence of job.result.payload.evidence) {
      records.set(evidence.evidence_id, {
        evidenceId: evidence.evidence_id,
        data: evidence.data,
      })
    }
  }

  for (const evidence of job.spec.research_request?.research_input.evidence ?? []) {
    records.set(evidence.evidence_id, {
      evidenceId: evidence.evidence_id,
      observationEndDate: evidence.observation_end_date,
      data: evidence.data,
    })
  }

  for (const evidence of storedEvidence) {
    const existing = records.get(evidence.evidence_id)
    records.set(evidence.evidence_id, {
      ...existing,
      evidenceId: evidence.evidence_id,
      data: evidence.data,
    })
  }

  return [...records.values()]
}

function reconcileTerminalState(
  agents: Iterable<WorkflowAgent>,
  jobState: WorkflowStatus,
  completedAt: number,
): void {
  if (jobState !== 'completed' && jobState !== 'failed') return

  for (const agent of agents) {
    if (agent.status === 'running') {
      agent.status = jobState === 'failed' ? 'failed' : 'completed'
      agent.completedAt = completedAt
      agent.durationSeconds = duration(agent.startedAt, completedAt)
    } else if (agent.id !== ROOT_AGENT_ID && agent.status === 'pending') {
      agent.status = 'skipped'
    }

    for (const tool of agent.tools) {
      if (tool.status !== 'running') continue
      tool.status = 'unresolved'
      tool.completedAt = completedAt
    }
  }
}

export function mapRuntimeJobToWorkflow(
  job: RuntimeJob,
  trace: TraceEvent[],
  storedEvidence: AnalystEvidenceRecord[] = [],
  evidenceStatus: WorkflowEvidenceStatus = 'ready',
  evidenceError: string | null = null,
): RuntimeWorkflowViewModel {
  const orderedTrace = [...trace].sort((left, right) => left.ts - right.ts)
  const jobState = workflowStatus(job.status)
  const rootCompletedAt = jobState === 'completed' || jobState === 'failed'
    ? job.updated_at
    : undefined
  const result = resultText(job.result)

  const root: WorkflowAgent = {
    id: ROOT_AGENT_ID,
    name: ROOT_AGENT_ID,
    displayName: job.spec.workflow_kind === 'full' ? 'Full Research Workflow' : 'Orchestrator',
    kind: 'orchestrator',
    stage: 'workflow',
    team: 'workflow',
    groupId: 'workflow',
    groupLabel: 'Research workflow',
    description: rootDescription(job.spec.workflow_kind),
    order: 0,
    status: jobState,
    summary: result ?? job.error,
    startedAt: job.created_at,
    completedAt: rootCompletedAt,
    durationSeconds: duration(job.created_at, rootCompletedAt),
    outputAttempts: [],
    activities: [],
    tools: [],
  }

  const agents = new Map<string, WorkflowAgent>([[root.id, root]])
  for (const definition of initialStageDefinitions(job.spec.workflow_kind)) {
    agents.set(definition.id, createWorkflowAgent(definition, job.created_at))
  }

  const genericValidation = createValidationStageDefinitions()
  if (job.spec.workflow_kind !== 'analyst') {
    for (const definition of genericValidation) {
      agents.set(definition.id, createWorkflowAgent(definition, job.created_at))
    }
  }

  const activeStageKeys = new Map<string, Set<string>>()
  const activeAgentIds: string[] = []
  const validationGroups = new Map<string, Record<string, string>>()
  let activeValidationExecutionId: string | undefined
  let analystOrder = ANALYST_SPECIALIST_DEFINITIONS.length

  const ensureDynamicAnalyst = (name: string, startedAt: number): WorkflowAgent => {
    const id = name.replace(/^ask_/, '')
    const existing = agents.get(id)
    if (existing) return existing

    const agent = createWorkflowAgent({
      id,
      stage: id,
      displayName: humanizeWorkflowName(id),
      kind: 'agent',
      team: 'analyst',
      groupId: 'analyst',
      groupLabel: 'Analyst Team',
      description: 'Runs specialist analysis selected for this research question.',
      order: 11 + analystOrder,
    }, startedAt, 'running')
    analystOrder += 1
    agents.set(id, agent)
    return agent
  }

  const ensureValidationGroup = (executionId: string): Record<string, string> => {
    const existing = validationGroups.get(executionId)
    if (existing) return existing

    if (job.spec.workflow_kind !== 'validation') {
      for (const definition of genericValidation) agents.delete(definition.id)
    }

    const definitions = createValidationStageDefinitions(executionId, validationGroups.size)
    const roles: Record<string, string> = {}
    for (const definition of definitions) {
      const role = definition.id.match(/^validation_(\w+)_\d+$/)?.[1]
      if (role) roles[role] = definition.id
      agents.set(definition.id, createWorkflowAgent(definition, job.created_at, 'pending', executionId))
    }
    validationGroups.set(executionId, roles)
    return roles
  }

  const validationNodeId = (role: string): string | undefined => {
    if (activeValidationExecutionId) {
      return validationGroups.get(activeValidationExecutionId)?.[role]
    }
    return `validation_${role}`
  }

  const stageNode = (event: TraceEvent): WorkflowAgent | undefined => {
    const stage = event.name ?? ''
    if (stage === 'analyst_selection' || stage === 'analyst_handoff') return agents.get(stage)
    if (stage.endsWith('_analyst') && !stage.includes('orchestrator')) {
      return ensureDynamicAnalyst(stage, event.ts)
    }

    const researchId = RESEARCH_STAGE_ALIASES[stage]
    if (researchId) return agents.get(researchId)

    const validationRole = VALIDATION_STAGE_ALIASES[stage]
    if (validationRole) {
      const executionId = job.spec.workflow_kind === 'validation'
        ? undefined
        : event.execution_id ?? activeValidationExecutionId
      const id = executionId
        ? ensureValidationGroup(executionId)[validationRole]
        : validationNodeId(validationRole)
      return id ? agents.get(id) : undefined
    }
    return undefined
  }

  const actorNode = (actor: string, executionId?: string | null): WorkflowAgent | undefined => {
    const normalized = actor.replace(/^ask_/, '')
    if (normalized === ROOT_AGENT_ID) return undefined
    const direct = agents.get(normalized)
    if (direct) return direct

    const researchId = RESEARCH_STAGE_ALIASES[normalized]
    if (researchId) return agents.get(researchId)

    const validationRole = VALIDATION_STAGE_ALIASES[normalized]
    if (validationRole) {
      const scopedExecutionId = job.spec.workflow_kind === 'validation' ? undefined : executionId
      const id = scopedExecutionId
        ? ensureValidationGroup(scopedExecutionId)[validationRole]
        : validationNodeId(validationRole)
      if (id) return agents.get(id)
    }

    if (normalized === 'research_orchestrator') {
      return [...activeAgentIds].reverse()
        .map((id) => agents.get(id))
        .find((agent) => agent?.team === 'research')
    }
    if (normalized === 'validation_orchestrator') {
      const id = validationNodeId('experiment')
      return id ? agents.get(id) : undefined
    }
    if (normalized === 'full_flow_orchestrator') return agents.get('analyst_handoff')
    return undefined
  }

  const activate = (agent: WorkflowAgent, stageKey: string, ts: number) => {
    let active = activeStageKeys.get(agent.id)
    if (!active) {
      active = new Set()
      activeStageKeys.set(agent.id, active)
    }
    if (agent.status === 'pending' || agent.status === 'skipped') agent.startedAt = ts
    if (agent.status === 'completed') agent.outputAttempts = []
    agent.status = 'running'
    agent.completedAt = undefined
    agent.durationSeconds = undefined
    active.add(stageKey)
    if (!activeAgentIds.includes(agent.id)) activeAgentIds.push(agent.id)
  }

  const finish = (agent: WorkflowAgent, stageKey: string, ts: number, status: WorkflowStatus) => {
    const active = activeStageKeys.get(agent.id)
    active?.delete(stageKey)
    if (status === 'failed') {
      agent.status = 'failed'
    } else if (agent.status !== 'failed' && (!active || active.size === 0)) {
      agent.status = status
    }
    if (!active || active.size === 0) {
      agent.completedAt = ts
      agent.durationSeconds = duration(agent.startedAt, ts)
      const index = activeAgentIds.lastIndexOf(agent.id)
      if (index >= 0) activeAgentIds.splice(index, 1)
    }
  }

  orderedTrace.forEach((event, index) => {
    const activity = makeActivity(event, index, job.created_at)
    if (activity) root.activities.push(activity)

    if (event.kind === 'workflow_stage' && event.name === 'finalist_validation') {
      const status = eventStatus(event)
      const executionId = event.execution_id ?? eventDetail(event)
      if (status === 'started' && executionId) {
        activeValidationExecutionId = executionId
        ensureValidationGroup(executionId)
      } else if (executionId && !validationGroups.has(executionId)) {
        ensureValidationGroup(executionId)
        activeValidationExecutionId = executionId
      }
    }

    if (event.kind === 'workflow_stage') {
      const target = stageNode(event)
      if (target) {
        if (activity) target.activities.push(activity)
        const status = eventStatus(event)
        const stageKey = event.name ?? target.stage
        if (status === 'started' || status === 'repair_started') {
          activate(target, stageKey, event.ts)
        } else if (status === 'failed') {
          finish(target, stageKey, event.ts, 'failed')
        } else if (status === 'skipped') {
          finish(target, stageKey, event.ts, 'skipped')
        } else if (status === 'completed') {
          finish(target, stageKey, event.ts, 'completed')
        }
        const detail = eventDetail(event)
        if (detail && event.name !== 'finalist_validation') target.summary = detail
      }

      if (event.name === 'finalist_validation' && eventStatus(event) !== 'started') {
        activeValidationExecutionId = undefined
      }
      return
    }

    if (event.kind === 'artifact') {
      const artifact = parseStageArtifact(event)
      const target = artifact ? stageNode(event) : undefined
      if (artifact && target) {
        target.artifact = artifact
        target.summary = artifactSummary(artifact)
      }
      return
    }

    if (event.kind === 'subagent_start') {
      const name = agentNameFromEvent(event, agents.size)
      const target = ensureDynamicAnalyst(name, event.ts)
      activate(target, 'subagent', event.ts)
      if (activity) target.activities.push(activity)
      return
    }

    if (event.kind === 'subagent_end') {
      const directName = event.name?.replace(/^ask_/, '')
      const target = (directName ? agents.get(directName) : undefined)
        ?? agents.get(activeAgentIds.at(-1) ?? '')
      if (target) {
        if (activity) target.activities.push(activity)
        target.summary = event.text ? structuredEventSummary(event.text) : null
        finish(target, 'subagent', event.ts, 'completed')
      }
      return
    }

    if (event.kind === 'text' && event.text) {
      const selectedAnalysts = selectedAnalystIds(event.text)
      if (selectedAnalysts) {
        for (const definition of ANALYST_SPECIALIST_DEFINITIONS) {
          const specialist = agents.get(definition.id)
          if (specialist?.status === 'pending' && !selectedAnalysts.has(definition.id)) {
            specialist.status = 'skipped'
          }
        }
      }

      const handoffPayload = parseResearchHandoffPayload(event.text)
      if (handoffPayload) {
        const target = agents.get('analyst_handoff')
        if (target) {
          target.handoffPayload = handoffPayload
          if (activity) target.activities.push(activity)
        }
        // Individual Analyst text events are progressive and best-effort. The
        // accepted handoff is the durable, normalized record of the reports
        // that actually reached Research, so use it to repair a specialist
        // node when its final text event was not retained in the trace.
        for (const report of handoffPayload.analyst_reports) {
          const analyst = ensureDynamicAnalyst(analystStage(report), event.ts)
          analyst.analystReport = report
          analyst.summary = analystSummary(report)
        }
        return
      }

      const report = parseAnalystReport(event.text)
      if (report) {
        const traceActor = actorNode(event.actor)
        const target = traceActor?.team === 'analyst'
          ? traceActor
          : ensureDynamicAnalyst(analystStage(report), event.ts)
        target.analystReport = report
        target.summary = analystSummary(report)
        if (activity) target.activities.push(activity)
        return
      }
    }

    const uniqueActiveIds = [...new Set(activeAgentIds)]
    const unambiguousActiveAgent = uniqueActiveIds.length === 1
      ? agents.get(uniqueActiveIds[0] ?? '')
      : undefined
    const analystToolStage = event.name ? ANALYST_TOOL_STAGES[event.name] : undefined
    const analystToolAgent = analystToolStage
      ? ensureDynamicAnalyst(analystToolStage, event.ts)
      : undefined
    const validationToolRole = event.name ? VALIDATION_TOOL_ROLES[event.name] : undefined
    const validationToolId = validationToolRole
      ? validationNodeId(validationToolRole)
      : undefined
    const validationToolAgent = validationToolId
      ? agents.get(validationToolId)
      : undefined
    const target = actorNode(event.actor, event.execution_id)
      ?? analystToolAgent
      ?? validationToolAgent
      ?? unambiguousActiveAgent
      ?? root
    if (target !== root && activity) target.activities.push(activity)

    if (event.kind === 'text' && event.text) {
      const attempt = event.attempt ?? 1
      const previous = target.outputAttempts.at(-1)
      if (previous?.attempt === attempt) {
        previous.text += event.text
        previous.updatedAt = event.ts
      } else {
        target.outputAttempts.push({ attempt, text: event.text, updatedAt: event.ts })
      }
      target.summary = structuredEventSummary(event.text)
    }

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

  applyResultSummaries(agents, job.result)
  reconcileTerminalState(agents.values(), jobState, job.updated_at)

  // A validated empty report is a completed lookup, even if an earlier trace
  // records a failed parse/repair attempt for the same analyst.
  for (const agent of agents.values()) {
    if (!agent.analystReport || !isSuccessfulNoDataReport(agent.analystReport)) continue
    agent.status = 'completed'
    agent.completedAt ??= job.updated_at
    agent.durationSeconds = duration(agent.startedAt, agent.completedAt)
  }

  return {
    id: job.job_id,
    question: job.spec.message,
    workflowKind: job.spec.workflow_kind,
    status: jobState,
    createdAt: job.created_at,
    updatedAt: job.updated_at,
    result,
    resultEnvelope: job.result,
    evidence: workflowEvidence(job, storedEvidence),
    evidenceStatus,
    evidenceError,
    error: job.error,
    rootAgentId: ROOT_AGENT_ID,
    agents: [...agents.values()].sort((left, right) => left.order - right.order),
  }
}
