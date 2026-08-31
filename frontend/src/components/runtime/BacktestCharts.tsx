import { useMemo } from 'react'
import type { EChartsOption } from 'echarts'
import ReactECharts from 'echarts-for-react'

import type { BacktestChartPoint } from '@/api/runtimeTypes'
import { CHART_SERIES_COLORS, CHART_THEME } from '@/styles/chartTheme'

interface ChartSeries {
  name: string
  points: BacktestChartPoint[]
}

function finitePoints(points: BacktestChartPoint[]): BacktestChartPoint[] {
  return points.filter((point) => Number.isFinite(point.value) && Boolean(point.date))
}

function indexedPoints(points: BacktestChartPoint[]): Array<[string, number]> {
  const valid = finitePoints(points)
  const initial = valid[0]?.value
  if (!initial || !Number.isFinite(initial)) return []
  return valid.map((point) => [point.date, (point.value / initial) * 100])
}

function timeOption({
  series,
  area = false,
  unit,
}: {
  series: ChartSeries[]
  area?: boolean
  unit?: 'percent'
}): EChartsOption {
  const rendered = series.map((item, index) => {
    const color = CHART_SERIES_COLORS[index % CHART_SERIES_COLORS.length]
    const data = area
      ? finitePoints(item.points).map((point) => [point.date, point.value * 100])
      : indexedPoints(item.points)
    return {
      name: item.name,
      type: 'line' as const,
      data,
      showSymbol: false,
      connectNulls: false,
      lineStyle: { color, width: 2.25 },
      itemStyle: { color },
      areaStyle: area ? { color, opacity: 0.16 } : undefined,
    }
  })
  return {
    animationDuration: 550,
    animationEasing: 'cubicOut',
    aria: { enabled: true },
    color: [...CHART_SERIES_COLORS],
    grid: { top: 40, right: 18, bottom: 38, left: 54 },
    legend: rendered.length > 1 ? { top: 4, textStyle: { color: CHART_THEME.label, fontSize: 11 } } : undefined,
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: CHART_THEME.muted, type: 'dashed' } },
      backgroundColor: CHART_THEME.tooltipBackground,
      borderColor: CHART_THEME.axis,
      borderWidth: 1,
      extraCssText: 'border-radius: 12px;',
      textStyle: { color: CHART_THEME.content, fontSize: 12 },
      valueFormatter: (value) => `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(Number(value))}${unit === 'percent' ? '%' : ''}`,
    },
    xAxis: {
      type: 'time',
      axisLine: { lineStyle: { color: CHART_THEME.axis } },
      axisTick: { show: false },
      axisLabel: { color: CHART_THEME.label, fontSize: 10, hideOverlap: true },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitLine: { lineStyle: { color: CHART_THEME.grid, type: 'dashed' } },
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: CHART_THEME.label,
        fontSize: 10,
        formatter: (value: number) => `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(value)}${unit === 'percent' ? '%' : ''}`,
      },
    },
    series: rendered,
  }
}

function ChartSurface({ title, option }: { title: string; option: EChartsOption }) {
  return (
    <figure className="overflow-hidden rounded-lg border border-border bg-surface">
      <figcaption className="border-b border-border px-3 py-2.5 text-xs font-semibold text-content-secondary">{title}</figcaption>
      <div role="img" aria-label={title} className="h-56 w-full p-1">
        <ReactECharts option={option} style={{ height: '100%', width: '100%' }} notMerge lazyUpdate />
      </div>
    </figure>
  )
}

export function BacktestCharts({
  strategy,
  benchmark,
  benchmarkSymbol,
}: {
  strategy: { equity_curve: BacktestChartPoint[]; drawdown_series: BacktestChartPoint[] }
  benchmark?: { equity_curve: BacktestChartPoint[] } | null
  benchmarkSymbol: string
}) {
  const growthOption = useMemo(() => timeOption({
    series: [
      { name: 'Strategy', points: strategy.equity_curve },
      ...(benchmark ? [{ name: benchmarkSymbol, points: benchmark.equity_curve }] : []),
    ],
  }), [benchmark, benchmarkSymbol, strategy.equity_curve])
  const drawdownOption = useMemo(() => timeOption({
    series: [{ name: 'Strategy drawdown', points: strategy.drawdown_series }],
    area: true,
    unit: 'percent',
  }), [strategy.drawdown_series])

  if (finitePoints(strategy.equity_curve).length < 2 || finitePoints(strategy.drawdown_series).length < 2) return null
  return (
    <section className="space-y-3" aria-label="Historical backtest charts">
      <div className="grid gap-3 lg:grid-cols-2">
        <ChartSurface title="Growth of $100" option={growthOption} />
        <ChartSurface title="Strategy drawdown" option={drawdownOption} />
      </div>
      {!benchmark ? <p className="text-xs text-content-muted">Benchmark data was unavailable for this historical backtest.</p> : null}
      <details className="text-xs text-content-muted">
        <summary className="cursor-pointer font-semibold text-content-secondary">Underlying values</summary>
        <pre className="mt-2 max-h-64 overflow-auto rounded-lg bg-canvas p-3 text-[11px] leading-5">{JSON.stringify({ strategy, benchmark }, null, 2)}</pre>
      </details>
    </section>
  )
}
