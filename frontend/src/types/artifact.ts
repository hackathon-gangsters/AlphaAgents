import type { StrategyConfig } from '@/types/strategy'

export type ArtifactType =
  | 'data_exploration'
  | 'strategy_plan'
  | 'backtest'
  | 'advisor'
  | 'diagnostics'
  | 'comparison'
  | 'analysis_notebook'
  | 'post_backtest_analysis'
  | 'process'

export interface ChartPoint {
  label: string
  value: number
}

export interface Metric {
  label: string
  value: string
}

export interface ValidationTimelineEntry {
  label: string
  content?: string
}

export interface DataExplorationPayload {
  validationTimeline?: ValidationTimelineEntry[]
  metrics: Metric[]
  priceTrend: ChartPoint[]
  returnsDistribution: ChartPoint[]
  volatilitySeries: ChartPoint[]
  topMovers: Array<{ symbol: string; returnPct: number }>
}

export interface BacktestPayload {
  validationTimeline?: ValidationTimelineEntry[]
  metrics: Metric[]
  equityCurve: ChartPoint[]
  drawdownSeries: ChartPoint[]
  trades: Array<{
    symbol: string
    side: 'long' | 'short'
    entryDate: string
    exitDate: string
    pnlPct: number
    entryPrice?: number
    exitPrice?: number
    holdingDays?: number
  }>
  strategyConfig: StrategyConfig
  explanation: string[]
}

export interface StrategyPlanPayload {
  validationTimeline?: ValidationTimelineEntry[]
  status: string
  config: {
    universe: string[]
    startDate: string
    endDate: string
    entryRule: string
    exitRule: string
    maxPositions: number
    fillTiming: string
    tradingFeePct: number
    symbolCount: number
  }
  generatedCode: string
  preview: string
}

export interface DiagnosticsPayload {
  keyDrivers: string[]
  pnlByPeriod: ChartPoint[]
  costSensitivity: Array<{ feePct: number; totalReturnPct: number }>
}

export interface ComparisonPayload {
  summary: string[]
  variantMetrics: Array<{
    name: string
    totalReturn: string
    maxDrawdown: string
    winRate: string
  }>
  equityCurves: Array<{
    name: string
    points: ChartPoint[]
  }>
}

export type AnalysisNotebookBlockKind = 'backtest' | 'metric' | 'table' | 'chart' | 'text' | 'error'

interface AnalysisNotebookBlockBase {
  id: string
  kind: AnalysisNotebookBlockKind
  title: string
  sourceTool: string
  dataRef?: string
  rationale?: string
  createdAt: string
}

export interface AnalysisNotebookMetricBlock extends AnalysisNotebookBlockBase {
  kind: 'metric'
  content: {
    label: string
    value: string | number
  }
}

export interface AnalysisNotebookTableBlock extends AnalysisNotebookBlockBase {
  kind: 'table'
  content: {
    columns: string[]
    rows: Array<Record<string, string | number | null>>
  }
}

export interface AnalysisNotebookChartBlock extends AnalysisNotebookBlockBase {
  kind: 'chart'
  content: {
    chartType:
      | 'line'
      | 'area'
      | 'bar'
      | 'histogram'
      | 'scatter'
      | 'heatmap'
      | 'candlestick'
      | 'boxplot'
      | 'waterfall'
      | 'treemap'
    xKey?: string
    yKey?: string
    data: Array<Record<string, string | number>>
  }
}

export interface AnalysisNotebookTextBlock extends AnalysisNotebookBlockBase {
  kind: 'text'
  content: {
    body: string
    refs?: string[]
  }
}

export interface AnalysisNotebookErrorBlock extends AnalysisNotebookBlockBase {
  kind: 'error'
  content: {
    errorType: string
    message: string
    retryCount?: number
  }
}

export interface AnalysisNotebookBacktestBlock extends AnalysisNotebookBlockBase {
  kind: 'backtest'
  content: {
    runId: string
    strategy: string
    metrics: Metric[]
  }
}

export type AnalysisNotebookBlock =
  | AnalysisNotebookBacktestBlock
  | AnalysisNotebookMetricBlock
  | AnalysisNotebookTableBlock
  | AnalysisNotebookChartBlock
  | AnalysisNotebookTextBlock
  | AnalysisNotebookErrorBlock

export interface AnalysisNotebookPayload {
  blocks: AnalysisNotebookBlock[]
}

export interface ProcessPayload {
  intent: string
  status: 'running' | 'completed' | 'failed'
  startedAt: string
  completedAt?: string
  error?: string
  streamingText?: string
  streamingTimeline?: ValidationTimelineEntry[]
  streamingToolStatus?: { tool: string; status: 'running' | 'done' } | null
  analysisStages?: Array<{
    name: string
    label: string
    index: number
    total: number
    status: 'running' | 'complete' | 'failed' | 'rewind'
    thinking: string
    toolCalls: Array<{
      tool: string
      args: Record<string, unknown>
      result?: string
      status: 'running' | 'done'
    }>
    output?: string
  }>
}

export type ArtifactPayload =
  | DataExplorationPayload
  | StrategyPlanPayload
  | BacktestPayload
  | DiagnosticsPayload
  | ComparisonPayload
  | AnalysisNotebookPayload
  | ProcessPayload

export interface ResearchArtifact {
  id: string
  type: ArtifactType
  title: string
  createdAt: string
  inputsSummary: string
  resultSummary: string
  payload: ArtifactPayload
}
