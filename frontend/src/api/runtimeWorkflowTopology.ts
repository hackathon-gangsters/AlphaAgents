import type {
  WorkflowAgent,
  WorkflowNodeKind,
  WorkflowStatus,
  WorkflowTeam,
} from '@/api/runtimeWorkflowTypes'
import type { WorkflowKind } from '@/api/runtimeTypes'

export interface WorkflowStageDefinition {
  id: string
  stage: string
  displayName: string
  kind: WorkflowNodeKind
  team: WorkflowTeam
  groupId: string
  groupLabel: string
  description: string
  order: number
}

export const ROOT_AGENT_ID = 'orchestrator'

const ANALYST_PLANNER: WorkflowStageDefinition = {
  id: 'analyst_selection',
  stage: 'analyst_selection',
  displayName: 'Research Planner',
  kind: 'agent',
  team: 'analyst',
  groupId: 'analyst',
  groupLabel: 'Analyst Team',
  description: 'Selects the specialist analysts needed for the research question.',
  order: 10,
}

export const ANALYST_SPECIALIST_DEFINITIONS: WorkflowStageDefinition[] = [
  {
    id: 'news_analyst',
    stage: 'news_analyst',
    displayName: 'News Analyst',
    kind: 'agent',
    team: 'analyst',
    groupId: 'analyst',
    groupLabel: 'Analyst Team',
    description: 'Retrieves and synthesizes news and macro events for an asset.',
    order: 11,
  },
  {
    id: 'sentiment_analyst',
    stage: 'sentiment_analyst',
    displayName: 'Sentiment Analyst',
    kind: 'agent',
    team: 'analyst',
    groupId: 'analyst',
    groupLabel: 'Analyst Team',
    description: 'Assesses retail and social sentiment for an asset.',
    order: 12,
  },
  {
    id: 'fundamental_analyst',
    stage: 'fundamental_analyst',
    displayName: 'Fundamental Analyst',
    kind: 'agent',
    team: 'analyst',
    groupId: 'analyst',
    groupLabel: 'Analyst Team',
    description: "Analyzes an asset's financials and valuation.",
    order: 13,
  },
  {
    id: 'market_analyst',
    stage: 'market_analyst',
    displayName: 'Market Analyst',
    kind: 'agent',
    team: 'analyst',
    groupId: 'analyst',
    groupLabel: 'Analyst Team',
    description: 'Analyzes price, volume, volatility, and drawdowns for an asset.',
    order: 14,
  },
  {
    id: 'macro_analyst',
    stage: 'macro_analyst',
    displayName: 'Macro Analyst',
    kind: 'agent',
    team: 'analyst',
    groupId: 'analyst',
    groupLabel: 'Analyst Team',
    description: 'Analyzes economic time series, releases, and derived macro measures.',
    order: 15,
  },
]

const ANALYST_HANDOFF: WorkflowStageDefinition = {
  id: 'analyst_handoff',
  stage: 'analyst_handoff',
  displayName: 'Evidence Bundle',
  kind: 'artifact',
  team: 'handoff',
  groupId: 'analyst_handoff',
  groupLabel: 'Analyst handoff',
  description: 'Normalizes Analyst reports and evidence for the Research Team.',
  order: 20,
}

const RESEARCH_STAGES: WorkflowStageDefinition[] = [
  {
    id: 'thesis_researcher',
    stage: 'thesis_researcher',
    displayName: 'Thesis Researcher',
    kind: 'agent',
    team: 'research',
    groupId: 'research',
    groupLabel: 'Research Team',
    description: 'Forms falsifiable theses from the evidence authorized by the Analyst handoff.',
    order: 30,
  },
  {
    id: 'strategy_researcher',
    stage: 'strategy_researcher',
    displayName: 'Strategy Researcher',
    kind: 'agent',
    team: 'research',
    groupId: 'research',
    groupLabel: 'Research Team',
    description: 'Turns completed theses into frozen, parameterized strategy families.',
    order: 31,
  },
  {
    id: 'strategy_preflight',
    stage: 'strategy_preflight',
    displayName: 'Strategy Preflight',
    kind: 'deterministic',
    team: 'research',
    groupId: 'research',
    groupLabel: 'Research Team',
    description: 'Checks strategy source, parameters, and dry-run constraints before acquiring data.',
    order: 32,
  },
  {
    id: 'discovery_backtests',
    stage: 'discovery_backtests',
    displayName: 'Discovery Backtests',
    kind: 'deterministic',
    team: 'research',
    groupId: 'research',
    groupLabel: 'Research Team',
    description: 'Freezes the discovery specification and evaluates candidate configurations on older data.',
    order: 33,
  },
  {
    id: 'strategy_selector',
    stage: 'strategy_selector',
    displayName: 'Strategy Selector',
    kind: 'agent',
    team: 'research',
    groupId: 'research',
    groupLabel: 'Research Team',
    description: 'Selects eligible discovery baselines for untouched validation.',
    order: 34,
  },
]

const CAMPAIGN_RESULT: WorkflowStageDefinition = {
  id: 'final_gate',
  stage: 'final_gate',
  displayName: 'Research Campaign Result',
  kind: 'artifact',
  team: 'campaign',
  groupId: 'campaign',
  groupLabel: 'Campaign result',
  description: 'Preserves the terminal campaign outcome and independent validation verdicts.',
  order: 60,
}

export const RESEARCH_STAGE_ALIASES: Record<string, string> = {
  thesis_researcher: 'thesis_researcher',
  strategy_researcher: 'strategy_researcher',
  strategy_researcher_repair: 'strategy_researcher',
  strategy_preflight: 'strategy_preflight',
  discovery_specification: 'discovery_backtests',
  discovery_acquisition: 'discovery_backtests',
  discovery_execution: 'discovery_backtests',
  strategy_selector: 'strategy_selector',
  final_gate: 'final_gate',
}

export const VALIDATION_STAGE_ALIASES: Record<string, 'experiment' | 'performance' | 'risk' | 'robustness' | 'verdict'> = {
  finalist_validation: 'experiment',
  specification: 'experiment',
  acquisition: 'experiment',
  execution: 'experiment',
  performance_investigator: 'performance',
  performance_investigator_fallback: 'performance',
  risk_investigator: 'risk',
  risk_investigator_fallback: 'risk',
  robustness_investigator: 'robustness',
  robustness_investigator_fallback: 'robustness',
  verdict: 'verdict',
  report: 'verdict',
}

export function humanizeWorkflowName(value: string): string {
  return value
    .replace(/^ask_/, '')
    .replace(/_subagent$/, '')
    .split('_')
    .filter(Boolean)
    .map((part) => `${part[0]?.toUpperCase() ?? ''}${part.slice(1)}`)
    .join(' ')
}

export function initialStageDefinitions(kind: WorkflowKind): WorkflowStageDefinition[] {
  if (kind === 'analyst') return [ANALYST_PLANNER, ...ANALYST_SPECIALIST_DEFINITIONS]
  if (kind === 'validation') return []
  if (kind === 'research') return [...RESEARCH_STAGES, CAMPAIGN_RESULT]
  return [
    ANALYST_PLANNER,
    ...ANALYST_SPECIALIST_DEFINITIONS,
    ANALYST_HANDOFF,
    ...RESEARCH_STAGES,
    CAMPAIGN_RESULT,
  ]
}

export function createValidationStageDefinitions(
  executionId?: string,
  validationIndex = 0,
): WorkflowStageDefinition[] {
  const suffix = executionId ? `_${validationIndex + 1}` : ''
  const groupId = executionId ? `validation_${validationIndex + 1}` : 'validation'
  const groupLabel = executionId ? `Validation Team · ${executionId}` : 'Validation Team'
  const baseOrder = 40 + validationIndex * 6

  const definition = (
    role: 'experiment' | 'performance' | 'risk' | 'robustness' | 'verdict',
    displayName: string,
    kind: WorkflowNodeKind,
    description: string,
    offset: number,
  ): WorkflowStageDefinition => ({
    id: `validation_${role}${suffix}`,
    stage: role === 'experiment'
      ? 'finalist_validation'
      : role === 'verdict' ? 'verdict' : `${role}_investigator`,
    displayName,
    kind,
    team: 'validation',
    groupId,
    groupLabel,
    description,
    order: baseOrder + offset,
  })

  return [
    definition('experiment', 'Validation Experiment', 'deterministic', 'Runs the frozen finalist on its untouched validation window.', 0),
    definition('performance', 'Performance Investigator', 'agent', 'Interprets return, attribution, and consistency evidence.', 1),
    definition('risk', 'Risk Investigator', 'agent', 'Interprets drawdown, volatility, and tail-risk evidence.', 2),
    definition('robustness', 'Robustness Investigator', 'agent', 'Checks parameter, subperiod, cost, and execution sensitivity.', 3),
    definition('verdict', 'Research Judge', 'agent', 'Synthesizes the investigator conclusions into an evidence-backed verdict.', 4),
  ]
}

export function createWorkflowAgent(
  definition: WorkflowStageDefinition,
  startedAt: number,
  status: WorkflowStatus = 'pending',
  executionId?: string,
): WorkflowAgent {
  return {
    ...definition,
    name: definition.stage,
    status,
    startedAt,
    executionId,
    summary: null,
    outputAttempts: [],
    activities: [],
    tools: [],
  }
}
