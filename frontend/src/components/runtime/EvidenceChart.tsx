import { useMemo } from 'react'
import type { EChartsOption } from 'echarts'
import ReactECharts from 'echarts-for-react'

import { CHART_SERIES_COLORS, CHART_THEME } from '@/styles/chartTheme'
import type { EvidenceChartModel } from './evidenceChartModel'

function formatValue(value: unknown, unit?: EvidenceChartModel['unit']): string {
  if (typeof value !== 'number') return String(value ?? '—')
  const formatted = new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 }).format(value)
  return unit === 'percent' ? `${formatted}%` : formatted
}

export function EvidenceChart({ model }: { model: EvidenceChartModel }) {
  const option = useMemo<EChartsOption>(() => ({
    animationDuration: 550,
    animationEasing: 'cubicOut',
    aria: { enabled: true },
    color: [...CHART_SERIES_COLORS],
    grid: {
      top: model.series.length > 1 ? 42 : 20,
      right: 18,
      bottom: model.labels.length > 10 ? 54 : 36,
      left: 54,
      containLabel: false,
    },
    legend: model.series.length > 1
      ? { top: 4, textStyle: { color: CHART_THEME.label, fontSize: 11 } }
      : undefined,
    tooltip: {
      trigger: 'axis',
      axisPointer: {
        type: model.kind === 'bar' ? 'shadow' : 'line',
        lineStyle: { color: CHART_THEME.muted, type: 'dashed' },
        shadowStyle: { color: CHART_THEME.overlaySubtle },
      },
      backgroundColor: CHART_THEME.tooltipBackground,
      borderColor: CHART_THEME.axis,
      borderWidth: 1,
      extraCssText: 'border-radius: 12px;',
      textStyle: { color: CHART_THEME.content, fontSize: 12 },
      valueFormatter: (value) => formatValue(value, model.unit),
    },
    xAxis: {
      type: 'category',
      boundaryGap: model.kind === 'bar',
      data: model.labels,
      axisLine: { lineStyle: { color: CHART_THEME.axis } },
      axisTick: { show: false },
      axisLabel: {
        color: CHART_THEME.label,
        fontSize: 10,
        hideOverlap: true,
        rotate: model.labels.some((label) => label.length > 10) ? 28 : 0,
      },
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
        formatter: (value: number) => formatValue(value, model.unit),
      },
    },
    series: model.series.map((series, index) => {
      const color = CHART_SERIES_COLORS[index % CHART_SERIES_COLORS.length]
      if (model.kind === 'bar') {
        return {
          name: series.name,
          type: 'bar',
          data: series.values.map((value) => (
            value === null
              ? null
              : {
                  value,
                  itemStyle: {
                    color,
                    borderRadius: value < 0 ? [0, 0, 5, 5] : [5, 5, 0, 0],
                  },
                }
          )),
          barMaxWidth: 32,
          itemStyle: { color },
        }
      }
      return {
        name: series.name,
        type: 'line',
        data: series.values,
        smooth: model.labels.length < 40,
        showSymbol: model.labels.length <= 16,
        symbolSize: 6,
        connectNulls: false,
        lineStyle: { color, width: 2.25 },
        itemStyle: { color },
        areaStyle: model.kind === 'area' ? { color, opacity: 0.16 } : undefined,
      }
    }),
  }), [model])

  return (
    <figure className="overflow-hidden rounded-lg border border-border bg-surface">
      <figcaption className="border-b border-border px-3 py-2.5 text-xs font-semibold text-content-secondary">
        {model.title}
      </figcaption>
      <div role="img" aria-label={`${model.title} ${model.kind} chart`} className="h-52 w-full p-1">
        <ReactECharts option={option} style={{ height: '100%', width: '100%' }} notMerge lazyUpdate />
      </div>
    </figure>
  )
}
