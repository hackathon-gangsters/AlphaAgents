export interface Message {
  role: string
  content: string
}

export type WorkflowKind = 'analyst' | 'validation' | 'research' | 'full'

export interface ScalarParameter {
  value: string | boolean | number
  description: string
  unit?: string | null
}

export interface FrozenHypothesis {
  hypothesis_id: string
  hypothesis_version: number
  thesis: string
  rationale: string
  universe: string[]
  signal_description: string
  entry_rule: string
  exit_rule: string
  holding_period?: string | null
  parameters: Record<string, ScalarParameter>
  strategy_code: string
  warmup_trading_days: number
  max_positions: number
  benchmark: string
  supporting_evidence: string[]
}

export interface ValidationJobRequest {
  hypothesis: FrozenHypothesis
  as_of_date?: string
}

export interface EvidenceFinding {
  evidence_id: string
  claim: string
}

export interface AnalystOutput {
  analyst: string
  findings: EvidenceFinding[]
  limitations: string[]
}

export interface AnalystEvidenceRecord {
  evidence_id: string
  data: Record<string, unknown>
}

export interface ResearchEvidence {
  evidence_id: string
  observation_end_date: string
  data: Record<string, unknown>
}

export interface ResearchTeamInput {
  research_question: string
  analyst_reports: AnalystOutput[]
  evidence: ResearchEvidence[]
}

export interface ResearchJobRequest {
  research_input: ResearchTeamInput
  as_of_date: string
  benchmark?: string
}

export interface JobSpec {
  session_id: string
  message: string
  workflow_kind: WorkflowKind
  validation_request: ValidationJobRequest | null
  research_request: ResearchJobRequest | null
  history: Message[]
  skills: string[]
  params: Record<string, unknown>
}

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed'

export interface AnalystTextResult {
  text: string
}

export interface AnalystBundleResult {
  research_question: string
  analyst_reports: AnalystOutput[]
  evidence: AnalystEvidenceRecord[]
}

export interface SymbolCoverage {
  symbol: string
  requested_start_date: string
  requested_end_date: string
  actual_start_date: string | null
  actual_end_date: string | null
  observation_count: number
  has_test_window_data: boolean
}

export interface MarketDataSnapshotMetadata {
  request: {
    provider: string
    test_start_date: string
    test_end_date: string
    date_selection_rationale: string
    warmup_trading_days: number
    interval: string
    auto_adjust: boolean
    actions: boolean
    repair: boolean
    prepost: boolean
  }
  provider: string
  provider_library_version: string
  fetched_at: string
  data_hash: string
  coverage: SymbolCoverage[]
  warnings: string[]
}

export interface InvestigatorConclusion {
  conclusion_id: string
  text: string
  evidence_refs: string[]
}

export interface InvestigatorReport {
  investigator: string
  conclusions: InvestigatorConclusion[]
  limitations: string[]
}

export interface ValidationVerdict {
  outcome: string
  reasoning: string
  conclusion_refs: string[]
  evidence_refs: string[]
  limitations: string[]
}

export interface CompiledEvidenceView {
  experiment_id: string
  evidence_ref: string
  conclusion_ids: string[]
  view_type: string
  data: unknown
}

export interface RuntimeChartView {
  experiment_id: string
  evidence_ref: string
  view_type: 'line_chart' | 'area_chart' | 'bar_chart'
  data: unknown
}

export interface ProgressiveInvestigatorReport extends InvestigatorReport {
  views?: CompiledEvidenceView[]
  chart_views?: RuntimeChartView[]
}

export interface ValidationExperimentResult {
  experiment_id: string
  hypothesis_id: string
  status: 'completed' | 'insufficient_evidence'
  spec_hash: string
  data_snapshot: MarketDataSnapshotMetadata | null
  evidence: {
    experiment?: {
      data_hash?: string
    }
  } | null
  failure: {
    stage: string
    error_type: string
    message: string
  } | null
}

export interface ValidationRunResult {
  experiment: ValidationExperimentResult
  investigator_reports: InvestigatorReport[]
  verdict: ValidationVerdict
  report: {
    experiment_id: string
    views: CompiledEvidenceView[]
    chart_views?: RuntimeChartView[]
  }
}

export interface CampaignWindows {
  discovery_start_date: string
  discovery_end_date: string
  validation_start_date: string
  validation_end_date: string
  research_cutoff_date: string
}

export interface CandidateThesis {
  thesis_id: string
  claim: string
  mechanism: string
  rationale: string
  supporting_evidence: string[]
  conflicting_evidence: string[]
  falsification_criteria: string[]
}

export interface ThesisResearchResult {
  status: 'COMPLETED' | 'INSUFFICIENT_EVIDENCE'
  theses: CandidateThesis[]
  limitations: string[]
}

export interface StrategyParameterSet {
  parameter_set_id: 'low' | 'base' | 'high'
  parameters: Record<string, ScalarParameter>
  rationale: string
}

export interface StrategyFamilySpec {
  family_id: string
  thesis_id: string
  rationale: string
  universe: string[]
  benchmark: string
  signal_description: string
  entry_rule: string
  exit_rule: string
  holding_period: string | null
  strategy_code: string
  warmup_trading_days: number
  max_positions: number
  parameter_sets: StrategyParameterSet[]
  limitations: string[]
  family_hash: string | null
}

export interface StrategyResearchResult {
  families: StrategyFamilySpec[]
}

export interface PreflightConfigurationReport {
  parameter_set_id: 'low' | 'base' | 'high'
  errors: string[]
}

export interface PreflightFamilyReport {
  family_id: string
  status: 'ACCEPTED' | 'REJECTED'
  family_errors: string[]
  configurations: PreflightConfigurationReport[]
  frozen_family: StrategyFamilySpec | null
}

export interface StrategyPreflightReport {
  families: PreflightFamilyReport[]
  outcome: 'COMPLETED' | 'REPAIR_REQUIRED' | 'INSUFFICIENT_RESEARCH_EVIDENCE'
  repair_attempted: boolean
  initial_repair_errors: string[]
}

export interface BacktestMetrics {
  total_return_pct: number
  cagr_pct: number
  max_drawdown_pct: number
  sharpe_ratio: number
  sortino_ratio: number
  calmar_ratio: number
  annualized_volatility_pct: number
  downside_deviation_pct: number
  worst_day_return_pct: number
  win_rate_pct: number
  profit_factor: number | 'infinity'
  num_trades: number
  avg_holding_days: number
}

export interface DiscoveryRunSummary {
  run_id: string
  metrics: BacktestMetrics
  warnings: string[]
}

export interface BacktestChartPoint {
  date: string
  value: number
}

export interface DiscoveryCandidateChart {
  candidate_id: string
  benchmark_symbol: string
  equity_curve: BacktestChartPoint[]
  drawdown_series: BacktestChartPoint[]
}

export interface DiscoveryBenchmarkChart {
  symbol: string
  equity_curve: BacktestChartPoint[]
}

export interface DiscoveryChartData {
  candidates: DiscoveryCandidateChart[]
  benchmarks: DiscoveryBenchmarkChart[]
}

export interface ExperimentFailure {
  stage: string
  error_type: string
  message: string
}

export interface DiscoveryCandidateResult {
  candidate_id: string
  status: 'COMPLETED' | 'FAILED'
  baseline: DiscoveryRunSummary | null
  cost_stress: DiscoveryRunSummary | null
  delay_stress: DiscoveryRunSummary | null
  subperiods: DiscoveryRunSummary[]
  warnings: string[]
  eligibility_failures: string[]
  failure: ExperimentFailure | null
}

export interface SelectionDiagnostics {
  candidate_id: string
  eligible: boolean
  positive_subperiod_count: number
  worst_subperiod_sharpe_ratio: number
  subperiod_sharpe_range: number
  strongest_subperiod_profit_share_pct: number
  cost_stress_total_return_pct: number
  cost_stress_degradation_pct: number
  delay_stress_degradation_pct: number
  maximum_drawdown_pct: number
  baseline_trade_count: number
  family_configuration_agreement: number
  evidence_paths: string[]
}

export interface DiscoveryResult {
  specification: {
    campaign_id: string
    spec_hash: string | null
  }
  snapshot: MarketDataSnapshotMetadata | null
  benchmark?: DiscoveryRunSummary[]
  candidates: DiscoveryCandidateResult[]
  chart_data?: DiscoveryChartData | null
  diagnostics: SelectionDiagnostics[]
  failure: ExperimentFailure | null
}

export interface SelectionReason {
  text: string
  evidence_refs: string[]
}

export interface SelectedStrategy {
  candidate_id: string
  family_id: string
  reasons: SelectionReason[]
}

export interface StrategySelection {
  selections: SelectedStrategy[]
}

export interface ParameterVariantSpec {
  variant_id: string
  parameters: Record<string, ScalarParameter>
  rationale: string
}

export interface ValidationCandidate {
  hypothesis: FrozenHypothesis
  parameter_variants: ParameterVariantSpec[]
  discovery_lineage: {
    campaign_id: string
    discovery_spec_hash: string
    family_id: string
    family_hash: string
    selected_candidate_id: string
  }
}

export interface FinalistValidationResult {
  hypothesis_id: string
  result: ValidationRunResult
}

export interface ProgressiveValidationExperiment {
  experiment_id: string
  hypothesis_id: string
  status: 'completed' | 'insufficient_evidence'
  spec_hash: string
  data_snapshot: MarketDataSnapshotMetadata | null
  warnings: string[]
  attempt_history: Array<{ phase: string; attempt_number: number; status: string; error_type?: string | null; message?: string | null }>
  failure: ExperimentFailure | null
  performance_metrics: ValidationPerformanceMetrics | null
  risk_metrics: ValidationRiskMetrics | null
  chart_views?: RuntimeChartView[]
}

export interface ValidationPerformanceMetrics {
  total_return_pct: number
  benchmark_return_pct: number
  excess_return_pct: number
  cagr_pct: number
  sharpe_ratio: number
  win_rate_pct: number
  profit_factor: number | 'infinity'
  number_of_trades: number
}

export interface ValidationRiskMetrics {
  annualized_volatility_pct: number
  max_drawdown_pct: number
  sortino_ratio: number
  downside_deviation_pct: number
  worst_day_return_pct: number
}

export interface ProgressiveFinalistValidation {
  hypothesis_id: string
  experiment_id: string
  experiment_status: string
  investigator_reports: InvestigatorReport[]
  verdict: ValidationVerdict
  view_refs: string[]
}

export type RuntimeStageArtifactKind =
  | 'thesis_research_result'
  | 'strategy_research_result'
  | 'strategy_preflight_report'
  | 'discovery_result'
  | 'strategy_selection'
  | 'validation_experiment'
  | 'investigator_report'
  | 'validation_verdict'
  | 'finalist_validation_summary'

export interface RuntimeStageArtifactEnvelope {
  schema_version: '1'
  kind: RuntimeStageArtifactKind
  payload: unknown
}

export type CampaignOutcome =
  | 'COMPLETED'
  | 'INSUFFICIENT_RESEARCH_EVIDENCE'
  | 'DISCOVERY_INSUFFICIENT_EVIDENCE'
  | 'NO_ELIGIBLE_FINALISTS'

export interface ResearchCampaignResult {
  outcome: CampaignOutcome
  campaign_id: string
  windows: CampaignWindows
  theses: CandidateThesis[]
  strategy_families: StrategyFamilySpec[]
  discovery: DiscoveryResult | null
  selection: StrategySelection | null
  finalists: ValidationCandidate[]
  validations: FinalistValidationResult[]
  limitations: string[]
}

export type JobResultEnvelope =
  | {
      schema_version: string
      kind: 'analyst_text'
      payload: AnalystTextResult
    }
  | {
      schema_version: string
      kind: 'analyst_bundle'
      payload: AnalystBundleResult
    }
  | {
      schema_version: string
      kind: 'validation_run'
      payload: ValidationRunResult
    }
  | {
      schema_version: string
      kind: 'research_campaign'
      payload: ResearchCampaignResult
    }

export interface RuntimeJob {
  job_id: string
  spec: JobSpec
  status: JobStatus
  result: JobResultEnvelope | null
  error: string | null
  created_at: number
  updated_at: number
}

export interface WatchEntry {
  symbol: string
  threshold_pct: number
  reference_price: number | null
  last_close: number | null
  last_change_pct: number | null
  last_daily_change_pct: number | null
  last_checked_at: number | null
  last_triggered_at: number | null
  last_job_id: string | null
  added_at: number
}

export interface SymbolHit {
  symbol: string
  name: string
  sector: string
}

export interface NewsItem {
  symbol: string
  title: string
  publisher: string
  summary: string
  link: string
  published_at: string | null
}

export type TraceKind =
  | 'subagent_start'
  | 'subagent_end'
  | 'tool_call'
  | 'tool_result'
  | 'thought'
  | 'text'
  | 'artifact'
  | 'workflow_stage'
  | 'diagnostic'
  | 'done'

export interface TraceEvent {
  kind: TraceKind
  actor: string
  name: string | null
  text: string | null
  attempt: number | null
  execution_id: string | null
  ts: number
}
