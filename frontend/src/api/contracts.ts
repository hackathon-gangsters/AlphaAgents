import { env } from '@/config/env'
import { mockChatAdapter } from '@/api/mockAdapter'
import { realChatAdapter } from '@/api/realAdapter'
import { wsClient } from '@/api/wsClient'
import type { ArtifactData, ChatAdapter, ChatResponse, ValidationTimelineEntry, PromptResult, StreamEvent } from '@/types/api'
import { StreamEventType } from '@/types/api'
import { apiRequest } from '@/api/client'
import { useUiStore } from '@/store/uiStore'
import type {
  AnalysisNotebookBlock,
  AnalysisNotebookPayload,
  ArtifactPayload,
  ArtifactType,
  BacktestPayload,
  ChartPoint,
  Metric,
  ResearchArtifact,
  StrategyPlanPayload,
} from '@/types/artifact'
import type { FillTiming, StrategyConfig } from '@/types/strategy'

const adapter: ChatAdapter = env.useMockApi ? mockChatAdapter : realChatAdapter

const sessionId = `session_${Math.random().toString(36).slice(2, 10)}`

const makeArtifactId = (): string => `artifact_${Math.random().toString(36).slice(2, 10)}`

const nowIso = (): string => new Date().toISOString()

const BACKTEST_DEFAULT_UNIVERSE = 'AAPL, MSFT, NVDA'
const NOTEBOOK_BLOCK_KINDS = new Set(['backtest', 'metric', 'table', 'chart', 'text', 'error'])

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function getValue(source: Record<string, unknown>, keys: string[]): unknown {
  const matchingKey = keys.find((key) => key in source)
  if (!matchingKey) return undefined
  return source[matchingKey]
}

function toStringValue(value: unknown, fallback = ''): string {
  if (typeof value === 'string') return value
  if (typeof value === 'number') return String(value)
  return fallback
}

function toNumberValue(value: unknown, fallback = 0): number {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return fallback
}

function toOptionalNumberValue(value: unknown): number | undefined {
  if (value === undefined || value === null || value === '') return undefined
  return toNumberValue(value)
}

function normalizeMetrics(rawMetrics: unknown): Metric[] {
  if (Array.isArray(rawMetrics)) {
    return rawMetrics
      .filter(isRecord)
      .map((item) => ({
        label: toStringValue(getValue(item, ['label']), 'Metric'),
        value: toStringValue(getValue(item, ['value']), '-'),
      }))
  }

  if (isRecord(rawMetrics)) {
    return Object.entries(rawMetrics).map(([label, value]) => ({
      label,
      value: typeof value === 'number' ? value.toFixed(2) : toStringValue(value, '-'),
    }))
  }

  return []
}

function normalizeChartPoints(rawPoints: unknown): ChartPoint[] {
  if (!Array.isArray(rawPoints)) return []

  return rawPoints
    .map((point, index) => {
      if (!isRecord(point)) return null
      const label = toStringValue(
        getValue(point, ['label', 'date', 'time', 'x']),
        `P${index + 1}`,
      )
      const value = toNumberValue(getValue(point, ['value', 'y', 'equity', 'drawdown']), 0)
      return { label, value }
    })
    .filter((point): point is ChartPoint => point !== null)
}

function normalizeStrategyConfig(payload: Record<string, unknown>): StrategyConfig {
  const sourceCandidate = getValue(payload, ['strategyConfig', 'strategy_config'])
  const source = isRecord(sourceCandidate) ? sourceCandidate : {}
  const universeValue = getValue(source, ['universe'])
  const explicitUniverseSymbols = getValue(source, ['universeSymbols', 'universe_symbols', 'symbols'])
  const payloadUniverseSymbols = getValue(payload, ['symbols', 'universeSymbols', 'universe_symbols'])
  const universeSymbolsSource = Array.isArray(universeValue)
    ? universeValue
    : Array.isArray(explicitUniverseSymbols)
      ? explicitUniverseSymbols
      : Array.isArray(payloadUniverseSymbols)
        ? payloadUniverseSymbols
        : undefined
  const universeSymbols = Array.isArray(universeSymbolsSource)
    ? universeSymbolsSource.filter((symbol): symbol is string => typeof symbol === 'string')
    : undefined
  const universe = universeSymbols?.join(', ') ?? toStringValue(universeValue, BACKTEST_DEFAULT_UNIVERSE)

  return {
    universe,
    universeSymbols,
    startDate: toStringValue(getValue(source, ['startDate', 'start_date']), '2018-01-01'),
    endDate: toStringValue(getValue(source, ['endDate', 'end_date']), '2024-12-31'),
    entryRule: toStringValue(getValue(source, ['entryRule', 'entry_rule']), 'Momentum breakout entries'),
    exitRule: toStringValue(getValue(source, ['exitRule', 'exit_rule']), 'Risk-managed exits'),
    positionSizing: toStringValue(getValue(source, ['positionSizing', 'position_sizing']), 'equal_weight'),
    maxPositions: toNumberValue(getValue(source, ['maxPositions', 'max_positions']), 10),
    fillTiming: toStringValue(getValue(source, ['fillTiming', 'fill_timing']), 'next_day_open') as FillTiming,
    tradingFeePct: toNumberValue(getValue(source, ['tradingFeePct', 'trading_fee_pct']), 0.001),
    generatedCode: toStringValue(getValue(source, ['generatedCode', 'generated_code'])),
  }
}

function normalizeTrades(payload: Record<string, unknown>): BacktestPayload['trades'] {
  const rawTrades = getValue(payload, ['trades'])
  if (!Array.isArray(rawTrades)) return []

  return rawTrades.reduce<BacktestPayload['trades']>((normalizedTrades, trade) => {
    if (!isRecord(trade)) return normalizedTrades

    const rawSide = toStringValue(getValue(trade, ['side']), 'long')
    const side: 'long' | 'short' = rawSide === 'short' ? 'short' : 'long'

    const normalizedTrade: BacktestPayload['trades'][number] = {
      symbol: toStringValue(getValue(trade, ['symbol']), 'UNKNOWN'),
      side,
      entryDate: toStringValue(getValue(trade, ['entryDate', 'entry_date']), '-'),
      exitDate: toStringValue(getValue(trade, ['exitDate', 'exit_date']), '-'),
      pnlPct: toNumberValue(getValue(trade, ['pnlPct', 'pnl_pct']), 0),
    }

    const entryPrice = toOptionalNumberValue(getValue(trade, ['entryPrice', 'entry_price']))
    const exitPrice = toOptionalNumberValue(getValue(trade, ['exitPrice', 'exit_price']))
    const holdingDays = toOptionalNumberValue(getValue(trade, ['holdingDays', 'holding_days']))

    if (entryPrice !== undefined) normalizedTrade.entryPrice = entryPrice
    if (exitPrice !== undefined) normalizedTrade.exitPrice = exitPrice
    if (holdingDays !== undefined) normalizedTrade.holdingDays = holdingDays

    normalizedTrades.push(normalizedTrade)
    return normalizedTrades
  }, [])
}

function normalizeBacktestPayload(payload: Record<string, unknown>): BacktestPayload {
  const rawExplanation = getValue(payload, ['explanation'])
  const explanation = Array.isArray(rawExplanation)
    ? rawExplanation.filter((line): line is string => typeof line === 'string')
    : typeof rawExplanation === 'string'
      ? [rawExplanation]
      : []

  const rawTimeline = getValue(payload, ['validationTimeline'])
  const validationTimeline = Array.isArray(rawTimeline)
    ? rawTimeline.filter(isRecord).map((entry) => ({
        label: toStringValue(getValue(entry, ['label']), 'Step'),
        content: toStringValue(getValue(entry, ['content'])) || undefined,
      }))
    : undefined

  return {
    validationTimeline,
    metrics: normalizeMetrics(getValue(payload, ['metrics'])),
    equityCurve: normalizeChartPoints(getValue(payload, ['equityCurve', 'equity_curve'])),
    drawdownSeries: normalizeChartPoints(getValue(payload, ['drawdownSeries', 'drawdown_series'])),
    trades: normalizeTrades(payload),
    strategyConfig: normalizeStrategyConfig(payload),
    explanation,
  }
}

function normalizeAnalysisNotebookPayload(payload: Record<string, unknown>): AnalysisNotebookPayload {
  const rawBlocks = getValue(payload, ['blocks'])
  if (!Array.isArray(rawBlocks)) return { blocks: [] }

  const blocks = rawBlocks.reduce<AnalysisNotebookBlock[]>((normalizedBlocks, block, index) => {
    if (!isRecord(block)) return normalizedBlocks

    const rawKind = toStringValue(getValue(block, ['kind']), 'text')
    const kind = NOTEBOOK_BLOCK_KINDS.has(rawKind) ? rawKind : 'text'
    const contentCandidate = getValue(block, ['content'])

    normalizedBlocks.push({
      id: toStringValue(getValue(block, ['id']), `blk_${index + 1}`),
      kind: kind as AnalysisNotebookBlock['kind'],
      title: toStringValue(getValue(block, ['title']), 'Analysis Step'),
      sourceTool: toStringValue(getValue(block, ['sourceTool']), 'run_python'),
      dataRef: toStringValue(getValue(block, ['dataRef']), ''),
      rationale: toStringValue(getValue(block, ['rationale']), ''),
      createdAt: toStringValue(getValue(block, ['createdAt']), nowIso()),
      content: isRecord(contentCandidate) ? contentCandidate : {},
    } as AnalysisNotebookBlock)

    return normalizedBlocks
  }, [])

  return { blocks }
}

function normalizePayloadByType(type: ArtifactType, payload: Record<string, unknown>): ArtifactPayload {
  if (type === 'backtest') {
    return normalizeBacktestPayload(payload)
  }
  if (type === 'analysis_notebook' || type === 'post_backtest_analysis') {
    return normalizeAnalysisNotebookPayload(payload)
  }

  return payload as unknown as ArtifactPayload
}

function buildArtifactFromResponse(type: ArtifactType, payload: Record<string, unknown>): ResearchArtifact {
  const titles: Record<string, string> = {
    data_exploration: 'Data - Requested Slice',
    strategy_plan: 'Strategy - Plan Review',
    backtest: 'Backtest - Strategy Run',
    advisor: 'Advisor - Strategy Recommendation',
    diagnostics: 'Diagnostics - Performance Drivers',
    comparison: 'Comparison - Strategy Variants',
    analysis_notebook: 'Analysis Notebook',
    post_backtest_analysis: 'Post-Backtest Analysis',
  }

  return {
    id: makeArtifactId(),
    type,
    title: titles[type] ?? 'Result',
    createdAt: nowIso(),
    inputsSummary: '',
    resultSummary: 'Result ready',
    payload: normalizePayloadByType(type, payload),
  }
}

export async function sendMessage(message: string): Promise<PromptResult> {
  const response: ChatResponse = await adapter.chat({
    session_id: sessionId,
    message,
  })

  const artifacts: ResearchArtifact[] = []

  if (response.data && response.data.type !== 'general') {
    artifacts.push(buildArtifactFromResponse(response.data.type, response.data.payload))
  }

  return {
    type: 'chat_response',
    message: response.message,
    artifacts: artifacts.length > 0 ? artifacts : undefined,
  }
}

export function sendMessageStream(message: string): Promise<PromptResult> {
  const store = useUiStore.getState()

  return new Promise<PromptResult>((resolve, reject) => {
    const timelineAccumulator: ValidationTimelineEntry[] = []
    let hasStartedProcessArtifact = false

    const isAnalysisIntent = () => useUiStore.getState().streamingIntent === 'post_backtest_analysis'
    const syncProcessArtifact = (intent: string) => {
      const state = useUiStore.getState()
      if (!hasStartedProcessArtifact) {
        state.startProcessArtifact(intent)
        hasStartedProcessArtifact = true
        return
      }

      state.updateActiveProcessArtifact({ intent, status: 'running', error: undefined })
    }

    const handleEvent = (event: StreamEvent) => {
      const state = useUiStore.getState()

      switch (event.type) {
        case StreamEventType.INTENT:
          state.setStreamingIntent(event.payload)
          syncProcessArtifact(event.payload)
          break

        case StreamEventType.TEXT_DELTA:
          state.appendStreamingText(event.payload)
          break

        case StreamEventType.TIMELINE: {
          const entry = JSON.parse(event.payload) as ValidationTimelineEntry
          state.addStreamingTimelineEntry(entry)
          timelineAccumulator.push(entry)
          break
        }

        case StreamEventType.STAGE_START: {
          const { stage, label, index, total } = JSON.parse(event.payload) as {
            stage: string; label: string; index: number; total: number
          }
          state.addAnalysisStage({ name: stage, label, index, total })
          break
        }

        case StreamEventType.STAGE_END: {
          const { stage, status, output } = JSON.parse(event.payload) as {
            stage: string; status: 'complete' | 'failed' | 'rewind'; output?: string
          }
          state.endAnalysisStage(stage, status, output)
          break
        }

        case StreamEventType.THINKING: {
          if (isAnalysisIntent()) {
            state.appendAnalysisThinking(event.payload)
          }
          break
        }

        case StreamEventType.TOOL_START: {
          const { tool, args } = JSON.parse(event.payload) as { tool: string; args: Record<string, unknown> }
          if (isAnalysisIntent()) {
            state.addAnalysisToolCall(tool, args ?? {})
          }
          useUiStore.setState({ streamingText: '' })
          state.setStreamingToolStatus({ tool, status: 'running' })
          break
        }

        case StreamEventType.TOOL_END: {
          const { tool: endedTool, summary } = JSON.parse(event.payload) as { tool: string; summary?: string }
          if (isAnalysisIntent()) {
            state.endAnalysisToolCall(endedTool, summary ?? '')
          }
          state.setStreamingToolStatus({ tool: endedTool, status: 'done' })
          break
        }

        case StreamEventType.ARTIFACT: {
          const artifactData = JSON.parse(event.payload) as ArtifactData
          if (artifactData.type !== 'general') {
            const payload = artifactData.payload as Record<string, unknown>
            payload.validationTimeline = timelineAccumulator
            state.addArtifact(
              buildArtifactFromResponse(artifactData.type as unknown as ArtifactType, payload),
            )
          }
          break
        }

        case StreamEventType.DONE:
          state.completeActiveProcessArtifact('completed')
          state.finalizeStreaming()
          resolve({
            type: 'chat_response',
            message: event.payload,
          })
          break

        case StreamEventType.ERROR:
          state.completeActiveProcessArtifact('failed', event.payload)
          state.finalizeStreaming()
          reject(new Error(event.payload))
          break

        default:
          break
      }
    }

    wsClient.onDisconnect(() => {
      const state = useUiStore.getState()
      state.completeActiveProcessArtifact('failed', 'Connection lost. Please try again.')
      state.finalizeStreaming()
      reject(new Error('Connection lost. Please try again.'))
    })

    if (!wsClient.connected) {
      wsClient.connect(handleEvent)
      const waitForOpen = setInterval(() => {
        if (wsClient.connected) {
          clearInterval(waitForOpen)
          wsClient.send(store.sessionId, message)
        }
      }, 50)
    } else {
      wsClient.setHandler(handleEvent)
      wsClient.send(store.sessionId, message)
    }
  })
}

export async function runStrategy(plan: StrategyPlanPayload): Promise<ResearchArtifact> {
  const response = await apiRequest<ChatResponse>('/api/run-strategy', {
    method: 'POST',
    body: JSON.stringify({
      session_id: sessionId,
      entry_rule: plan.config.entryRule,
      exit_rule: plan.config.exitRule,
      generated_code: plan.generatedCode,
      start_date: plan.config.startDate,
      end_date: plan.config.endDate,
      symbols: plan.config.universe,
      max_positions: plan.config.maxPositions,
      fill_timing: plan.config.fillTiming,
      trading_fee_pct: plan.config.tradingFeePct,
    }),
  })

  if (!response.data) {
    throw new Error('Backtest returned no artifact data')
  }

  if (response.data.type === 'backtest' && isRecord(response.data.payload)) {
    const payload = response.data.payload
    const sourceCandidate = getValue(payload, ['strategyConfig', 'strategy_config'])
    const source = isRecord(sourceCandidate) ? sourceCandidate : null
    const existingUniverse = source ? getValue(source, ['universe']) : undefined
    const hasUniverseArray = Array.isArray(existingUniverse)
    const existingSymbols = source
      ? getValue(source, ['universeSymbols', 'universe_symbols', 'symbols'])
      : undefined
    const hasSymbolsArray = Array.isArray(existingSymbols)

    // Ensure backtest artifacts keep full symbol list for Universe Show/Hide in UI.
    if (!hasUniverseArray && !hasSymbolsArray) {
      if (source) {
        source.universeSymbols = plan.config.universe
      } else {
        payload.strategy_config = { universeSymbols: plan.config.universe }
      }
    }
  }

  return buildArtifactFromResponse(response.data.type as unknown as ArtifactType, response.data.payload)
}
