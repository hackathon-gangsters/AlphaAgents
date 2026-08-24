import { useMemo } from 'react'
import type { EChartsOption } from 'echarts'
import ReactECharts from 'echarts-for-react'
import type { DataExplorationPayload } from '@/types/artifact'

interface Props {
  payload: DataExplorationPayload
}

const CHART_AXIS_STROKE = '#52525b'
const CHART_TICK_STYLE = { fill: '#d4d4d8', fontSize: 12 }
const CHART_TOOLTIP_BG = '#18181b'

export function DataExplorationView({ payload }: Props) {
  const shouldShowTopMovers = payload.topMovers.length > 1

  const priceTrendOptions = useMemo<EChartsOption>(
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
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: payload.priceTrend.map((point) => point.label),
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
      series: [
        {
          type: 'line',
          smooth: true,
          showSymbol: false,
          lineStyle: { color: '#ff6800', width: 2.5 },
          areaStyle: {
            color: {
              type: 'linear',
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: 'rgba(255,104,0,0.35)' },
                { offset: 1, color: 'rgba(255,104,0,0.03)' },
              ],
            },
          },
          data: payload.priceTrend.map((point) => point.value),
        },
      ],
    }),
    [payload.priceTrend],
  )

  const returnsDistributionOptions = useMemo<EChartsOption>(
    () => ({
      animationDuration: 700,
      animationEasing: 'cubicOut',
      grid: { top: 16, right: 20, bottom: 28, left: 42 },
      tooltip: {
        trigger: 'axis',
        axisPointer: {
          type: 'shadow',
          shadowStyle: { color: 'rgba(63,63,70,0.25)' },
        },
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: '#52525b',
        borderWidth: 1,
        extraCssText: 'border-radius: 12px;',
        textStyle: { color: '#f4f4f5', fontSize: 12 },
        valueFormatter: (value) => String(value),
      },
      xAxis: {
        type: 'category',
        data: payload.returnsDistribution.map((point) => point.label),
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
      series: [
        {
          type: 'bar',
          data: payload.returnsDistribution.map((point) => point.value),
          itemStyle: {
            color: {
              type: 'linear',
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: '#ff6800' },
                { offset: 1, color: '#ef5d28' },
              ],
            },
            borderRadius: [6, 6, 0, 0],
          },
          barMaxWidth: 28,
        },
      ],
    }),
    [payload.returnsDistribution],
  )

  return (
    <div className="space-y-16">
      <div className="grid grid-cols-2 gap-x-3 gap-y-5">
        {payload.metrics.map((metric) => (
          <div key={metric.label} className="p-1">
            <p className="text-xs text-zinc-400">{metric.label}</p>
            <p className="text-lg font-semibold text-zinc-100">{metric.value}</p>
          </div>
        ))}
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-zinc-100">Price Trend</h3>
        <div className="h-56">
          <ReactECharts option={priceTrendOptions} style={{ height: '100%', width: '100%' }} notMerge lazyUpdate />
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-zinc-100">Returns Distribution</h3>
        <div className="h-48">
          <ReactECharts
            option={returnsDistributionOptions}
            style={{ height: '100%', width: '100%' }}
            notMerge
            lazyUpdate
          />
        </div>
      </div>

      {shouldShowTopMovers ? (
        <div>
          <h3 className="mb-2 text-sm font-semibold text-zinc-100">Top Movers</h3>
          <div className="space-y-3 text-sm">
            {payload.topMovers.map((mover) => (
              <div key={mover.symbol} className="flex items-center justify-between px-1 py-2">
                <span className="font-medium text-zinc-100">{mover.symbol}</span>
                <span className={mover.returnPct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                  {mover.returnPct.toFixed(1)}%
                </span>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  )
}
