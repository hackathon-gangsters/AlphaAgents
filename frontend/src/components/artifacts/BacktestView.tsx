import { useMemo, useState } from 'react'
import type { EChartsOption } from 'echarts'
import ReactECharts from 'echarts-for-react'
import { usePromptSubmission } from '@/hooks/usePromptSubmission'
import { CHART_THEME } from '@/styles/chartTheme'
import type { BacktestPayload } from '@/types/artifact'

interface Props {
  payload: BacktestPayload
}

interface ConfigItem {
  label: string
  value: string
}

const CHART_AXIS_STROKE = CHART_THEME.axis
const CHART_TICK_STYLE = { fill: CHART_THEME.label, fontSize: 12 }
const CHART_TOOLTIP_BG = CHART_THEME.tooltipBackground
const INITIAL_VISIBLE_TRADES = 10
const TRADE_PAGE_SIZE_OPTIONS = [10, 25, 50, 100] as const
const MAX_VISIBLE_PAGE_BUTTONS = 7
type PaginationItem = number | 'ellipsis-left' | 'ellipsis-right'

const formatFeeBps = (feePct?: number): string => {
  if (typeof feePct !== 'number') return '-'
  return `${(feePct * 10000).toFixed(0)} bps`
}

const formatLabelValue = (value: string): string =>
  value
    .split('_')
    .map((word) => (word ? `${word[0].toUpperCase()}${word.slice(1)}` : word))
    .join(' ')

const formatDateRange = (startDate: string, endDate: string): string => `${startDate} - ${endDate}`

const formatUniverseSummary = (universe: string, universeSymbols?: string[]): string => {
  if (universeSymbols?.length) return `${universeSymbols.length} stocks`

  const universeCountMatch = universe.match(/^(\d+)\s+stocks/i)
  if (universeCountMatch?.[1]) return `${universeCountMatch[1]} stocks`

  return universe
}

const formatMetricLabel = (rawLabel: string): string => {
  if (!rawLabel.includes('_')) return rawLabel
  if (rawLabel.endsWith('_pct')) return formatLabelValue(rawLabel.replace(/_pct$/, ''))
  return formatLabelValue(rawLabel)
}

const formatMetricValue = (rawLabel: string, rawValue: string): string => {
  const numericValue = Number(rawValue)
  const hasNumericValue = Number.isFinite(numericValue)

  if (rawLabel.endsWith('_pct') && hasNumericValue) return `${numericValue.toFixed(2)}%`
  if (rawLabel.endsWith('_count') && hasNumericValue) return `${Math.round(numericValue)}`
  if (rawLabel.endsWith('_ratio') && hasNumericValue) return numericValue.toFixed(2)

  return rawValue
}

const buildTradePaginationItems = (currentPage: number, totalPages: number): PaginationItem[] => {
  if (totalPages <= MAX_VISIBLE_PAGE_BUTTONS) {
    return Array.from({ length: totalPages }, (_, index) => index + 1)
  }

  if (currentPage <= 4) {
    return [1, 2, 3, 4, 5, 'ellipsis-right', totalPages]
  }

  if (currentPage >= totalPages - 3) {
    return [1, 'ellipsis-left', totalPages - 4, totalPages - 3, totalPages - 2, totalPages - 1, totalPages]
  }

  return [1, 'ellipsis-left', currentPage - 1, currentPage, currentPage + 1, 'ellipsis-right', totalPages]
}

const formatYAxisTick = (value: number): string => {
  const absoluteValue = Math.abs(value)
  if (absoluteValue >= 1000) {
    return value.toLocaleString(undefined, { maximumFractionDigits: 0 })
  }
  if (absoluteValue >= 1) {
    return value.toLocaleString(undefined, { maximumFractionDigits: 2 })
  }
  return value.toLocaleString(undefined, { maximumFractionDigits: 4 })
}

const getNiceStepSize = (range: number, targetTicks = 6): number => {
  if (!Number.isFinite(range) || range <= 0) return 1

  const roughStep = range / targetTicks
  const magnitude = 10 ** Math.floor(Math.log10(roughStep))
  const normalized = roughStep / magnitude

  if (normalized <= 1) return magnitude
  if (normalized <= 2) return 2 * magnitude
  if (normalized <= 5) return 5 * magnitude
  return 10 * magnitude
}

const getPaddedValueBounds = (
  values: number[],
  paddingRatio = 0.04,
): { min: number; max: number } | null => {
  if (values.length === 0) return null

  const minValue = Math.min(...values)
  const maxValue = Math.max(...values)
  const spread = maxValue - minValue

  if (spread === 0) {
    const baselinePadding = Math.max(Math.abs(minValue) * paddingRatio, 1)
    const paddedMin = minValue - baselinePadding
    const paddedMax = maxValue + baselinePadding
    const step = getNiceStepSize(paddedMax - paddedMin)
    return {
      min: Math.floor(paddedMin / step) * step,
      max: Math.ceil(paddedMax / step) * step,
    }
  }

  const padding = spread * paddingRatio
  const paddedMin = minValue - padding
  const paddedMax = maxValue + padding
  const step = getNiceStepSize(paddedMax - paddedMin)

  return {
    min: Math.floor(paddedMin / step) * step,
    max: Math.ceil(paddedMax / step) * step,
  }
}

const buildLineChartOptions = (
  labels: string[],
  values: number[],
  lineColor: string,
  areaGradientTop: string,
  areaGradientBottom: string,
  useTightYAxis = false,
): EChartsOption => {
  const yAxisBounds = useTightYAxis ? getPaddedValueBounds(values) : null
  return {
  animationDuration: 700,
  animationEasing: 'cubicOut',
  grid: { top: 20, right: 20, bottom: 28, left: 42 },
  tooltip: {
    trigger: 'axis',
    axisPointer: {
      type: 'line',
      lineStyle: { color: CHART_THEME.muted, width: 1, type: 'dashed' },
    },
    backgroundColor: CHART_TOOLTIP_BG,
    borderColor: CHART_THEME.axis,
    borderWidth: 1,
    extraCssText: 'border-radius: 12px;',
    textStyle: { color: CHART_THEME.content, fontSize: 12 },
    valueFormatter: (value) => String(value),
  },
  xAxis: {
    type: 'category',
    boundaryGap: false,
    data: labels,
    axisLine: { lineStyle: { color: CHART_AXIS_STROKE } },
    axisTick: { show: false },
    axisLabel: { color: CHART_TICK_STYLE.fill, fontSize: CHART_TICK_STYLE.fontSize },
  },
  yAxis: {
    type: 'value',
    ...(yAxisBounds ? { min: yAxisBounds.min, max: yAxisBounds.max, scale: true } : {}),
    splitLine: { lineStyle: { color: CHART_THEME.grid, type: 'dashed' } },
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: {
      color: CHART_TICK_STYLE.fill,
      fontSize: CHART_TICK_STYLE.fontSize,
      ...(yAxisBounds ? { formatter: (value: string | number) => formatYAxisTick(Number(value)) } : {}),
    },
  },
  series: [
    {
      type: 'line',
      smooth: true,
      showSymbol: false,
      lineStyle: { color: lineColor, width: 2.5 },
      areaStyle: {
        color: {
          type: 'linear',
          x: 0,
          y: 0,
          x2: 0,
          y2: 1,
          colorStops: [
            { offset: 0, color: areaGradientTop },
            { offset: 1, color: areaGradientBottom },
          ],
        },
      },
      data: values,
    },
  ],
  }
}

export function BacktestView({ payload }: Props) {
  const [isSymbolsOpen, setIsSymbolsOpen] = useState(false)
  const [tradePage, setTradePage] = useState(1)
  const [tradesPerPage, setTradesPerPage] = useState(INITIAL_VISIBLE_TRADES)

  const equityChartOptions = useMemo<EChartsOption>(
    () => ({
      ...buildLineChartOptions(
        payload.equityCurve.map((point) => point.label),
        payload.equityCurve.map((point) => point.value),
        CHART_THEME.primary,
        CHART_THEME.primaryArea,
        CHART_THEME.primaryAreaFade,
        true,
      ),
    }),
    [payload.equityCurve],
  )

  const drawdownChartOptions = useMemo<EChartsOption>(
    () => ({
      ...buildLineChartOptions(
        payload.drawdownSeries.map((point) => point.label),
        payload.drawdownSeries.map((point) => point.value),
        CHART_THEME.danger,
        CHART_THEME.dangerArea,
        CHART_THEME.dangerAreaFade,
      ),
    }),
    [payload.drawdownSeries],
  )

  const strategyConfigItems: ConfigItem[] = [
    {
      label: 'Universe',
      value: formatUniverseSummary(payload.strategyConfig.universe, payload.strategyConfig.universeSymbols),
    },
    {
      label: 'Date range',
      value: formatDateRange(payload.strategyConfig.startDate, payload.strategyConfig.endDate),
    },
    { label: 'Position sizing', value: formatLabelValue(payload.strategyConfig.positionSizing) },
    { label: 'Fill timing', value: formatLabelValue(payload.strategyConfig.fillTiming) },
    { label: 'Max positions', value: String(payload.strategyConfig.maxPositions) },
    { label: 'Trading fee', value: formatFeeBps(payload.strategyConfig.tradingFeePct) },
  ]
  const strategySummaryLastRowStartIndex =
    strategyConfigItems.length % 2 === 0 ? strategyConfigItems.length - 2 : strategyConfigItems.length - 1
  const metricsLastRowStartIndex =
    payload.metrics.length % 2 === 0 ? payload.metrics.length - 2 : payload.metrics.length - 1
  const totalTradePages = Math.max(1, Math.ceil(payload.trades.length / tradesPerPage))
  const currentTradePage = Math.min(tradePage, totalTradePages)
  const tradePageStartIndex = (currentTradePage - 1) * tradesPerPage
  const visibleTrades = payload.trades.slice(tradePageStartIndex, tradePageStartIndex + tradesPerPage)
  const tradePaginationItems = buildTradePaginationItems(currentTradePage, totalTradePages)

  const { isBusy, submitPrompt } = usePromptSubmission()

  const analysisActions = [
    {
      label: 'Full Analysis',
      prompt: 'Run a full post-backtest analysis on these results',
      icon: () => (
        <svg viewBox="0 0 20 20" aria-hidden="true" className="size-4 shrink-0 stroke-current">
          <path d="M4 14l4-4 3 2 5-6" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" fill="none" />
          <path d="M4 4v12h12" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" fill="none" />
        </svg>
      ),
    },
    {
      label: 'Validate Strategy',
      prompt: 'Run the post-backtest analysis to validate if this strategy is real or overfit',
      icon: () => (
        <svg viewBox="0 0 20 20" aria-hidden="true" className="size-4 shrink-0 stroke-current">
          <path d="M10 3l6 3v4c0 3.5-2.5 6.5-6 8-3.5-1.5-6-4.5-6-8V6l6-3z" strokeWidth="1.6" strokeLinejoin="round" fill="none" />
          <path d="M7.5 10l2 2 3.5-4" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" fill="none" />
        </svg>
      ),
    },
    {
      label: 'Explain Drawdowns',
      prompt: 'Run the post-backtest analysis to explain the major drawdowns in this backtest',
      icon: () => (
        <svg viewBox="0 0 20 20" aria-hidden="true" className="size-4 shrink-0 stroke-current">
          <path d="M4 6l4 3 4-5 4 8" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" fill="none" />
          <path d="M4 16h12" strokeWidth="1.6" strokeLinecap="round" fill="none" />
        </svg>
      ),
    },
    {
      label: 'Cost Sensitivity',
      prompt: 'Run the post-backtest analysis to determine how sensitive these results are to transaction costs',
      icon: () => (
        <svg viewBox="0 0 20 20" aria-hidden="true" className="size-4 shrink-0 stroke-current">
          <path d="M4 5h12M4 10h12M4 15h12" strokeWidth="1.6" strokeLinecap="round" fill="none" />
          <circle cx="7" cy="5" r="1.5" strokeWidth="1.6" fill="none" />
          <circle cx="12" cy="10" r="1.5" strokeWidth="1.6" fill="none" />
          <circle cx="9" cy="15" r="1.5" strokeWidth="1.6" fill="none" />
        </svg>
      ),
    },
  ]

  return (
    <div className="space-y-10">
      <div>
        <h3 className="mb-3 text-sm font-semibold text-content">Analyze Results</h3>
        <div className="flex flex-wrap gap-2.5">
          {analysisActions.map((action) => {
            const ActionIcon = action.icon

            return (
              <button
                key={action.label}
                type="button"
                disabled={isBusy}
                onClick={() => submitPrompt(action.prompt)}
                className="group relative inline-flex h-10 items-center overflow-hidden rounded-lg border border-primary bg-primary px-4 text-sm font-semibold text-white transition hover:border-primary-hover hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-50"
              >
                <span className="relative inline-flex h-full items-center overflow-hidden">
                  <span className="inline-flex h-full items-center gap-2 transition-transform duration-200 group-hover:-translate-y-full">
                    <span className="text-white transition-colors duration-200">
                      <ActionIcon />
                    </span>
                    <span>{action.label}</span>
                  </span>
                  <span
                    aria-hidden="true"
                    className="absolute inset-0 inline-flex translate-y-full items-center gap-2 transition-transform duration-200 group-hover:translate-y-0"
                  >
                    <span className="text-white transition-colors duration-200">
                      <ActionIcon />
                    </span>
                    <span>{action.label}</span>
                  </span>
                </span>
              </button>
            )
          })}
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-content">Strategy Summary</h3>
        <div className="rounded-lg border border-border-strong bg-surface/80 p-4">
          <div className="grid grid-cols-1 gap-x-6 md:grid-cols-2">
            {strategyConfigItems.map((item, index) => (
              <div
                key={item.label}
                className={`flex items-center gap-3 border-b border-border/70 py-2.5 last:border-b-0 ${
                  index >= strategySummaryLastRowStartIndex ? 'md:border-b-0' : ''
                }`}
              >
                <p className="w-28 shrink-0 text-xs uppercase tracking-wide text-content-muted">{item.label}</p>
                {item.label === 'Universe' && payload.strategyConfig.universeSymbols?.length ? (
                  <div className="flex items-center gap-3">
                    <p className="text-sm font-medium text-content">{item.value}</p>
                    <div className="relative">
                      <button
                        type="button"
                        onClick={() => setIsSymbolsOpen((current) => !current)}
                        aria-expanded={isSymbolsOpen}
                        aria-controls="backtest-universe-symbols-popover"
                        className="w-14 rounded-lg border border-border-strong px-2 py-1 text-xs font-medium text-content-secondary transition hover:border-border-emphasis hover:text-content"
                      >
                        {isSymbolsOpen ? 'Hide' : 'Show'}
                      </button>
                      {isSymbolsOpen ? (
                        <div
                          id="backtest-universe-symbols-popover"
                          className="absolute bottom-full left-0 z-20 mb-2 w-max max-w-[17.5rem] rounded-lg border border-border-strong bg-surface/95 shadow-lg"
                        >
                          <div className="max-h-40 overflow-y-auto px-3 py-2">
                            <div className="flex flex-wrap gap-2">
                              {payload.strategyConfig.universeSymbols.map((symbol) => (
                                <span
                                  key={symbol}
                                  className="rounded-md border border-border-strong bg-surface-subtle/80 px-2 py-1 text-xs font-medium text-content-strong"
                                >
                                  {symbol}
                                </span>
                              ))}
                            </div>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  </div>
                ) : (
                  <p className="text-sm font-medium text-content">{item.value}</p>
                )}
              </div>
            ))}
          </div>
          <div className="mt-4 space-y-3 border-t border-border/70 pt-4">
            <div className="space-y-1.5">
              <p className="text-xs uppercase tracking-wide text-content-muted">Entry rule</p>
              <p className="text-sm leading-relaxed text-content-strong">{payload.strategyConfig.entryRule}</p>
            </div>
            <div className="space-y-1.5">
              <p className="text-xs uppercase tracking-wide text-content-muted">Exit rule</p>
              <p className="text-sm leading-relaxed text-content-strong">{payload.strategyConfig.exitRule}</p>
            </div>
          </div>
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-content">Backtest Metrics</h3>
        <div className="rounded-lg border border-border-strong bg-surface/80 p-4">
          <div className="grid grid-cols-1 gap-x-6 md:grid-cols-2">
            {payload.metrics.map((metric, index) => (
              <div
                key={metric.label}
                className={`flex items-center gap-3 border-b border-border/70 py-2.5 last:border-b-0 ${
                  index >= metricsLastRowStartIndex ? 'md:border-b-0' : ''
                }`}
              >
                <p className="w-28 shrink-0 text-xs uppercase tracking-wide text-content-muted">
                  {formatMetricLabel(metric.label)}
                </p>
                <p className="text-sm font-medium text-content">{formatMetricValue(metric.label, metric.value)}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-content">Equity Curve</h3>
        <div className="h-56">
          <ReactECharts
            option={equityChartOptions}
            style={{ height: '100%', width: '100%' }}
            notMerge
            lazyUpdate
          />
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-content">Drawdown</h3>
        <div className="h-48">
          <ReactECharts
            option={drawdownChartOptions}
            style={{ height: '100%', width: '100%' }}
            notMerge
            lazyUpdate
          />
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-content">Recent Trades</h3>
        <div className="rounded-xl border border-border-strong bg-surface/80 p-3">
          {payload.trades.length ? (
            <div className="mb-3 flex items-center justify-end">
              <label htmlFor="trades-per-page" className="flex items-center gap-2 text-xs text-content-tertiary">
                <span className="uppercase tracking-wide">Show</span>
                <select
                  id="trades-per-page"
                  value={tradesPerPage}
                  onChange={(event) => { setTradesPerPage(Number(event.target.value)); setTradePage(1) }}
                  className="h-8 rounded-lg border border-border-strong bg-surface px-2 text-xs font-medium text-content-strong outline-none transition-colors hover:border-border-emphasis focus:border-content-muted"
                  aria-label="Number of trades to display"
                >
                  {TRADE_PAGE_SIZE_OPTIONS.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
                <span className="uppercase tracking-wide">trades</span>
              </label>
            </div>
          ) : null}
          {visibleTrades.length ? (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[40rem] text-sm">
                  <thead>
                    <tr className="border-b border-border text-left">
                      <th className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-content-muted">Symbol</th>
                      <th className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-content-muted">Side</th>
                      <th className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-content-muted">
                        Entry Date
                      </th>
                      <th className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-content-muted">
                        Exit Date
                      </th>
                      <th className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-content-muted">Entry Px</th>
                      <th className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-content-muted">Exit Px</th>
                      <th className="px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-content-muted">
                        Hold (Days)
                      </th>
                      <th className="px-3 py-2 text-right text-[11px] font-semibold uppercase tracking-wide text-content-muted">
                        Return %
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleTrades.map((trade) => (
                      <tr
                        key={`${trade.symbol}-${trade.entryDate}-${trade.exitDate}`}
                        className="border-b border-border/70 transition-colors duration-200 last:border-b-0 hover:bg-surface-subtle/50"
                      >
                        <td className="px-3 py-2.5">
                          <span className="inline-flex rounded-full border border-border-strong bg-surface-subtle/80 px-2.5 py-1 text-xs font-semibold text-content">
                            {trade.symbol}
                          </span>
                        </td>
                        <td className="px-3 py-2.5">
                          <span
                            className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
                              trade.side === 'short'
                                ? 'bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/30'
                                : 'bg-sky-500/15 text-sky-300 ring-1 ring-sky-500/30'
                            }`}
                          >
                            {trade.side}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-xs text-content-secondary">{trade.entryDate}</td>
                        <td className="px-3 py-2.5 text-xs text-content-secondary">{trade.exitDate}</td>
                        <td className="px-3 py-2.5 text-content-strong">
                          {typeof trade.entryPrice === 'number' ? trade.entryPrice.toFixed(2) : '-'}
                        </td>
                        <td className="px-3 py-2.5 text-content-strong">
                          {typeof trade.exitPrice === 'number' ? trade.exitPrice.toFixed(2) : '-'}
                        </td>
                        <td className="px-3 py-2.5 text-content-secondary">{trade.holdingDays ?? '-'}</td>
                        <td className="px-3 py-2.5 text-right">
                          <span
                            className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${
                              trade.pnlPct >= 0
                                ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30'
                                : 'bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/30'
                            }`}
                          >
                            {trade.pnlPct.toFixed(1)}%
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {totalTradePages > 1 ? (
                <div className="mt-3 flex flex-wrap items-center justify-end gap-1.5">
                  <button
                    type="button"
                    onClick={() => setTradePage((page) => Math.max(1, page - 1))}
                    disabled={currentTradePage === 1}
                    className="rounded-lg border border-border-strong px-2.5 py-1.5 text-xs font-medium text-content-secondary transition-colors hover:border-border-emphasis hover:text-content disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Prev
                  </button>
                  {tradePaginationItems.map((item, index) =>
                    typeof item === 'number' ? (
                      <button
                        key={item}
                        type="button"
                        onClick={() => setTradePage(item)}
                        className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                          item === currentTradePage
                            ? 'border-content-muted bg-border-strong text-content'
                            : 'border-border-strong text-content-secondary hover:border-border-emphasis hover:text-content'
                        }`}
                        aria-current={item === currentTradePage ? 'page' : undefined}
                      >
                        {item}
                      </button>
                    ) : (
                      <span key={`${item}-${index}`} className="px-1 text-xs text-content-muted">
                        ...
                      </span>
                    ),
                  )}
                  <button
                    type="button"
                    onClick={() => setTradePage((page) => Math.min(totalTradePages, page + 1))}
                    disabled={currentTradePage === totalTradePages}
                    className="rounded-lg border border-border-strong px-2.5 py-1.5 text-xs font-medium text-content-secondary transition-colors hover:border-border-emphasis hover:text-content disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Next
                  </button>
                </div>
              ) : null}
            </>
          ) : (
            <div className="rounded-lg border border-dashed border-border-strong/80 bg-surface/60 px-4 py-6 text-center text-sm text-content-tertiary">
              No trades were generated in this backtest window.
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
