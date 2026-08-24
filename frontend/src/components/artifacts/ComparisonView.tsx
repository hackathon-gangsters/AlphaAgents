import { useMemo } from 'react'
import type { EChartsOption } from 'echarts'
import ReactECharts from 'echarts-for-react'
import type { ComparisonPayload } from '@/types/artifact'

interface Props {
  payload: ComparisonPayload
}

const CHART_AXIS_STROKE = '#52525b'
const CHART_TICK_STYLE = { fill: '#d4d4d8', fontSize: 12 }
const CHART_TOOLTIP_BG = '#18181b'
const SERIES_COLORS = ['#ff6800', '#ef5d28', '#f59e0b', '#fb7185']

export function ComparisonView({ payload }: Props) {
  const chartOptions = useMemo<EChartsOption>(
    () => ({
      animationDuration: 700,
      animationEasing: 'cubicOut',
      grid: { top: 20, right: 20, bottom: 28, left: 42 },
      tooltip: {
        trigger: 'axis',
        axisPointer: {
          type: 'line',
          lineStyle: { color: '#a1a1aa', width: 1, type: 'dashed' },
        },
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: '#52525b',
        borderWidth: 1,
        extraCssText: 'border-radius: 12px;',
        textStyle: { color: '#f4f4f5', fontSize: 12 },
        valueFormatter: (value) => String(value),
      },
      legend: {
        top: 0,
        right: 0,
        textStyle: { color: '#d4d4d8', fontSize: 12 },
        itemWidth: 12,
        itemHeight: 2,
      },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: payload.equityCurves[0]?.points.map((point) => point.label) ?? [],
        axisLine: { lineStyle: { color: CHART_AXIS_STROKE } },
        axisTick: { show: false },
        axisLabel: { color: CHART_TICK_STYLE.fill, fontSize: CHART_TICK_STYLE.fontSize },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: '#3f3f46', type: 'dashed' } },
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: CHART_TICK_STYLE.fill, fontSize: CHART_TICK_STYLE.fontSize },
      },
      series: payload.equityCurves.map((curve, index) => ({
        name: curve.name,
        type: 'line',
        smooth: true,
        showSymbol: false,
        lineStyle: { width: 2.2, color: SERIES_COLORS[index % SERIES_COLORS.length] },
        data: curve.points.map((point) => point.value),
      })),
    }),
    [payload.equityCurves],
  )

  return (
    <div className="space-y-16">
      <div>
        <h3 className="mb-2 text-sm font-semibold text-zinc-100">Summary</h3>
        <ul className="list-disc space-y-1 pl-5 text-sm text-zinc-300">
          {payload.summary.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-zinc-100">Variant Metrics</h3>
        <div className="space-y-3 text-sm">
          {payload.variantMetrics.map((variant) => (
            <div key={variant.name} className="grid grid-cols-4 gap-2 px-1 py-2 text-zinc-300">
              <span className="font-semibold text-zinc-100">{variant.name}</span>
              <span>{variant.totalReturn}</span>
              <span>{variant.maxDrawdown}</span>
              <span>{variant.winRate}</span>
            </div>
          ))}
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-zinc-100">Equity Curve Overlay</h3>
        <div className="h-56">
          <ReactECharts option={chartOptions} style={{ height: '100%', width: '100%' }} notMerge lazyUpdate />
        </div>
      </div>
    </div>
  )
}
