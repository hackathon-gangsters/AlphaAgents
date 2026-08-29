import { useMemo } from 'react'
import type { EChartsOption } from 'echarts'
import ReactECharts from 'echarts-for-react'
import { CHART_THEME } from '@/styles/chartTheme'
import type { DiagnosticsPayload } from '@/types/artifact'

interface Props {
  payload: DiagnosticsPayload
}

const CHART_AXIS_STROKE = CHART_THEME.axis
const CHART_TICK_STYLE = { fill: CHART_THEME.label, fontSize: 12 }
const CHART_TOOLTIP_BG = CHART_THEME.tooltipBackground

export function DiagnosticsView({ payload }: Props) {
  const chartOptions = useMemo<EChartsOption>(
    () => ({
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
        data: payload.pnlByPeriod.map((point) => point.label),
        axisLine: { lineStyle: { color: CHART_AXIS_STROKE } },
        axisTick: { show: false },
        axisLabel: { color: CHART_TICK_STYLE.fill, fontSize: CHART_TICK_STYLE.fontSize },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: CHART_THEME.grid, type: 'dashed' } },
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: CHART_TICK_STYLE.fill, fontSize: CHART_TICK_STYLE.fontSize },
      },
      series: [
        {
          type: 'line',
          smooth: true,
          showSymbol: false,
          lineStyle: { color: CHART_THEME.violet, width: 2.5 },
          areaStyle: {
            color: {
              type: 'linear',
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: CHART_THEME.violetArea },
                { offset: 1, color: CHART_THEME.violetAreaFade },
              ],
            },
          },
          data: payload.pnlByPeriod.map((point) => point.value),
        },
      ],
    }),
    [payload.pnlByPeriod],
  )

  return (
    <div className="space-y-16">
      <div>
        <h3 className="mb-2 text-sm font-semibold text-content">Key Drivers</h3>
        <ul className="list-disc space-y-1 pl-5 text-sm text-content-secondary">
          {payload.keyDrivers.map((driver) => (
            <li key={driver}>{driver}</li>
          ))}
        </ul>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-content">PnL by Period</h3>
        <div className="h-48">
          <ReactECharts option={chartOptions} style={{ height: '100%', width: '100%' }} notMerge lazyUpdate />
        </div>
      </div>
    </div>
  )
}
