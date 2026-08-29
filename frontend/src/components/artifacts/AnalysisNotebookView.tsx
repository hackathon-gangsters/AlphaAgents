import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { EChartsOption } from 'echarts'
import ReactECharts from 'echarts-for-react'
import { CHART_THEME } from '@/styles/chartTheme'
import type {
  AnalysisNotebookBlock,
  AnalysisNotebookChartBlock,
  AnalysisNotebookPayload,
} from '@/types/artifact'
import { renderMarkdownBody } from '@/utils/renderMarkdown'

interface Props {
  payload: AnalysisNotebookPayload
}

const CHART_AXIS_STROKE = CHART_THEME.axis
const CHART_TICK_STYLE = { fill: CHART_THEME.label, fontSize: 12 }
const CHART_TOOLTIP_BG = CHART_THEME.tooltipBackground

const FINAL_SYNTHESIS_TITLE_PATTERN = /(final\s*synthesis|synthesis|conclusion|narrative)/i
const THINKING_TAG_PATTERN = /^<\/think>\s*/i

type NotebookCardTone = 'synthesis' | 'evidence' | 'appendix'

const NOTEBOOK_CARD_BASE_CLASS = 'rounded-2xl border p-4 md:p-5'
const NOTEBOOK_CARD_TONE_CLASS: Record<NotebookCardTone, string> = {
  synthesis: 'border-border-strong/90 bg-surface/55 shadow-card',
  evidence: 'border-border/80 bg-surface/30',
  appendix: 'border-border/60 bg-surface/10',
}

type AnalysisNotebookTextBlock = Extract<AnalysisNotebookBlock, { kind: 'text' }>
type AnalysisNotebookMetricBlock = Extract<AnalysisNotebookBlock, { kind: 'metric' }>
type AnalysisNotebookTableBlock = Extract<AnalysisNotebookBlock, { kind: 'table' }>
type AnalysisNotebookRenderableDataBlock = AnalysisNotebookChartBlock | AnalysisNotebookMetricBlock | AnalysisNotebookTableBlock
type RenderableNotebookSection =
  | { kind: 'single'; block: AnalysisNotebookRenderableDataBlock }
  | { kind: 'metric-group'; id: string; metrics: AnalysisNotebookMetricBlock[] }

interface SynthesisSection {
  id: string
  title: string
  text: string
  refs: string[]
}

interface InlineRenderableBlock {
  ref: string
  block: AnalysisNotebookRenderableDataBlock
  anchorId: string
}

interface NotebookIndexItem {
  id: string
  title: string
  anchorId: string
  references: Array<{ id: string; title: string; anchorId: string }>
}

const DATE_VALUE_PATTERN = /^\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2})?$/
const DATE_COLUMN_PATTERN = /(date|start|end|time|timestamp)$/i
const PERCENT_COLUMN_PATTERN = /(pct|percent|drawdown|dd|ratio)$/i
const CURRENCY_COLUMN_PATTERN = /(^eq_|_px$|_price$|adj_close|notional|amount|balance|equity)/i
const EQUITY_SERIES_HINT_PATTERN = /(equity|nav|balance|portfolio(?:\s|_|-)?value|account(?:\s|_|-)?value|capital)/i

const toNumber = (value: string | number | undefined): number => {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  const parsed = Number(value ?? 0)
  return Number.isFinite(parsed) ? parsed : 0
}

const toLabel = (value: string | number | undefined, fallback: string): string => {
  if (typeof value === 'string' || typeof value === 'number') return String(value)
  return fallback
}

const toTitleLabel = (raw: string): string =>
  raw
    .replace(/_/g, ' ')
    .replace(/-/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/\b\w/g, (char) => char.toUpperCase())

const formatBlockTitle = (title: string): string => {
  const trimmed = title.trim()
  if (!trimmed) return 'Untitled'
  if (trimmed.includes('_') || trimmed.includes('-')) return toTitleLabel(trimmed)
  return trimmed
}

const formatDateValue = (raw: string): string => {
  const normalized = raw.replace(' ', 'T')
  const asDate = new Date(normalized)
  if (Number.isNaN(asDate.getTime())) return raw
  if (raw.includes('00:00:00')) return raw.slice(0, 10)
  return raw.replace('T', ' ')
}

const formatNumberByColumn = (value: number, column: string): string => {
  if (PERCENT_COLUMN_PATTERN.test(column)) {
    const normalized = Math.abs(value) <= 1 ? value * 100 : value
    return `${normalized.toFixed(2)}%`
  }

  if (CURRENCY_COLUMN_PATTERN.test(column)) {
    return value.toLocaleString(undefined, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })
  }

  if (Number.isInteger(value)) {
    return value.toLocaleString()
  }

  const maxFractionDigits = Math.abs(value) < 1 ? 6 : 3
  return value.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: maxFractionDigits,
  })
}

const formatTableCell = (value: string | number | null | undefined, column: string): string => {
  if (value === null || typeof value === 'undefined') return '-'

  if (typeof value === 'number') return formatNumberByColumn(value, column)

  const trimmed = String(value).trim()
  if (!trimmed) return '-'

  if (DATE_COLUMN_PATTERN.test(column) || DATE_VALUE_PATTERN.test(trimmed)) {
    return formatDateValue(trimmed)
  }

  const numericValue = Number(trimmed)
  if (Number.isFinite(numericValue) && trimmed !== '') {
    return formatNumberByColumn(numericValue, column)
  }

  return trimmed
}

const formatMetricValue = (metric: AnalysisNotebookMetricBlock): string => {
  const rawValue = metric.content.value
  const columnHint = metric.content.label || metric.title || 'value'

  if (typeof rawValue === 'number') {
    return formatNumberByColumn(rawValue, columnHint)
  }

  if (typeof rawValue === 'string') {
    const trimmed = rawValue.trim()
    if (!trimmed) return '-'
    const numericValue = Number(trimmed)
    if (Number.isFinite(numericValue)) {
      return formatNumberByColumn(numericValue, columnHint)
    }
    return trimmed
  }

  return '-'
}

const formatMetricName = (metric: AnalysisNotebookMetricBlock): string => {
  const title = metric.title.trim()
  if (title) return formatBlockTitle(title)
  if (metric.content.label) return toTitleLabel(metric.content.label)
  return 'Metric'
}

const joinClasses = (...classes: Array<string | false | null | undefined>): string => classes.filter(Boolean).join(' ')

const getBlockMeta = (block: AnalysisNotebookRenderableDataBlock): string => {
  if (block.kind === 'chart') return ''
  if (block.kind === 'metric') return block.content.label ? toTitleLabel(block.content.label) : 'Single value'
  return ''
}

const groupRenderableDataBlocks = (blocks: AnalysisNotebookRenderableDataBlock[]): RenderableNotebookSection[] => {
  const sections: RenderableNotebookSection[] = []
  const metricBuffer: AnalysisNotebookMetricBlock[] = []

  const flushMetricBuffer = () => {
    if (metricBuffer.length === 0) return
    if (metricBuffer.length === 1) {
      sections.push({ kind: 'single', block: metricBuffer[0] })
    } else {
      sections.push({
        kind: 'metric-group',
        id: `metric-group-${metricBuffer[0].id}`,
        metrics: [...metricBuffer],
      })
    }
    metricBuffer.length = 0
  }

  blocks.forEach((block) => {
    if (block.kind === 'metric') {
      metricBuffer.push(block)
      return
    }

    flushMetricBuffer()
    sections.push({ kind: 'single', block })
  })

  flushMetricBuffer()
  return sections
}

const buildSharedAxes = (labels: string[]): Pick<EChartsOption, 'xAxis' | 'yAxis'> => ({
  xAxis: {
    type: 'category',
    data: labels,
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
})

const getBarBorderRadius = (value: number): [number, number, number, number] => {
  if (value > 0) return [6, 6, 0, 0]
  if (value < 0) return [0, 0, 6, 6]
  return [6, 6, 6, 6]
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

const buildChartOption = (block: AnalysisNotebookChartBlock): EChartsOption => {
  const xKey = block.content.xKey ?? 'label'
  const yKey = block.content.yKey ?? 'value'
  const chartRows = block.content.data ?? []
  const fallbackLabels = chartRows.map((_, index) => `P${index + 1}`)
  const labels = chartRows.map((item, index) => toLabel(item[xKey] as string | number | undefined, fallbackLabels[index]))
  const values = chartRows.map((item) => toNumber(item[yKey] as string | number | undefined))

  if (block.content.chartType === 'heatmap') {
    const yCategoryKey = block.content.yKey ?? 'row'
    const valueKey = 'value'
    const xCategories = [...new Set(labels)]
    const yCategories = [
      ...new Set(
        chartRows.map((item, index) =>
          toLabel(item[yCategoryKey] as string | number | undefined, `R${index + 1}`),
        ),
      ),
    ]
    const heatmapPoints: [number, number, number][] = chartRows.map((item, index) => {
      const xLabel = labels[index]
      const yLabel = toLabel(item[yCategoryKey] as string | number | undefined, `R${index + 1}`)
      const heatValue = toNumber(item[valueKey] as string | number | undefined)
      return [xCategories.indexOf(xLabel), yCategories.indexOf(yLabel), heatValue]
    })
    const heatValues = heatmapPoints.map((point) => point[2])
    const minValue = heatValues.length ? Math.min(...heatValues) : 0
    const maxValue = heatValues.length ? Math.max(...heatValues) : 1

    return {
      animationDuration: 700,
      animationEasing: 'cubicOut',
      grid: { top: 20, right: 30, bottom: 40, left: 60 },
      tooltip: {
        position: 'top',
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: CHART_THEME.axis,
        borderWidth: 1,
        textStyle: { color: CHART_THEME.content, fontSize: 12 },
      },
      xAxis: {
        type: 'category',
        data: xCategories,
        splitArea: { show: true },
        axisLine: { lineStyle: { color: CHART_AXIS_STROKE } },
        axisLabel: { color: CHART_TICK_STYLE.fill, fontSize: CHART_TICK_STYLE.fontSize },
      },
      yAxis: {
        type: 'category',
        data: yCategories,
        splitArea: { show: true },
        axisLine: { lineStyle: { color: CHART_AXIS_STROKE } },
        axisLabel: { color: CHART_TICK_STYLE.fill, fontSize: CHART_TICK_STYLE.fontSize },
      },
      visualMap: {
        min: minValue,
        max: maxValue,
        calculable: true,
        orient: 'horizontal',
        left: 'center',
        bottom: 0,
        inRange: { color: [CHART_THEME.content, CHART_THEME.primaryHover, CHART_THEME.primary] },
        textStyle: { color: CHART_THEME.label },
      },
      series: [
        {
          type: 'heatmap',
          data: heatmapPoints,
          label: { show: false },
          emphasis: {
            itemStyle: {
              shadowBlur: 10,
              shadowColor: CHART_THEME.overlay,
            },
          },
        },
      ],
    }
  }

  if (block.content.chartType === 'bar' || block.content.chartType === 'histogram') {
    const { xAxis, yAxis } = buildSharedAxes(labels)
    const minValue = values.length > 0 ? Math.min(...values) : 0
    const maxValue = values.length > 0 ? Math.max(...values) : 0
    const yAxisMin = Math.min(0, minValue)
    const yAxisMax = Math.max(0, maxValue)
    const barSeriesData = values.map((value) => ({
      value,
      itemStyle: {
        color: CHART_THEME.primary,
        borderRadius: getBarBorderRadius(value),
      },
    }))
    return {
      animationDuration: 700,
      animationEasing: 'cubicOut',
      grid: { top: 20, right: 20, bottom: 28, left: 42 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: CHART_THEME.axis,
        borderWidth: 1,
        textStyle: { color: CHART_THEME.content, fontSize: 12 },
      },
      xAxis,
      yAxis: {
        ...yAxis,
        min: yAxisMin,
        max: yAxisMax,
      },
      series: [
        {
          type: 'bar',
          data: barSeriesData,
        },
      ],
    }
  }

  if (block.content.chartType === 'candlestick') {
    const openKey = 'open'
    const closeKey = 'close'
    const lowKey = 'low'
    const highKey = 'high'
    const candleData = chartRows.map((item) => [
      toNumber(item[openKey] as string | number | undefined),
      toNumber(item[closeKey] as string | number | undefined),
      toNumber(item[lowKey] as string | number | undefined),
      toNumber(item[highKey] as string | number | undefined),
    ])

    return {
      animationDuration: 700,
      animationEasing: 'cubicOut',
      grid: { top: 20, right: 20, bottom: 28, left: 42 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'cross' },
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: CHART_THEME.axis,
        borderWidth: 1,
        textStyle: { color: CHART_THEME.content, fontSize: 12 },
      },
      xAxis: {
        type: 'category',
        data: labels,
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
          type: 'candlestick',
          data: candleData,
          itemStyle: {
            color: CHART_THEME.primary,
            color0: CHART_THEME.danger,
            borderColor: CHART_THEME.primary,
            borderColor0: CHART_THEME.danger,
          },
        },
      ],
    }
  }

  if (block.content.chartType === 'boxplot') {
    const boxData = chartRows.map((item) => [
      toNumber(item.min as string | number | undefined),
      toNumber(item.q1 as string | number | undefined),
      toNumber(item.median as string | number | undefined),
      toNumber(item.q3 as string | number | undefined),
      toNumber(item.max as string | number | undefined),
    ])
    return {
      animationDuration: 700,
      animationEasing: 'cubicOut',
      grid: { top: 20, right: 20, bottom: 28, left: 42 },
      tooltip: {
        trigger: 'item',
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: CHART_THEME.axis,
        borderWidth: 1,
        textStyle: { color: CHART_THEME.content, fontSize: 12 },
      },
      xAxis: {
        type: 'category',
        data: labels,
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
          type: 'boxplot',
          data: boxData,
          itemStyle: {
            borderColor: CHART_THEME.primary,
            borderWidth: 1.5,
            color: CHART_THEME.primaryAreaSoft,
          },
        },
      ],
    }
  }

  if (block.content.chartType === 'waterfall') {
    const starts: number[] = []
    let cumulative = 0
    values.forEach((value) => {
      starts.push(cumulative)
      cumulative += value
    })
    const waterfallBars = values.map((value) => ({
      value,
      itemStyle: {
        color: value >= 0 ? CHART_THEME.primary : CHART_THEME.danger,
        borderRadius: value >= 0 ? [6, 6, 0, 0] : [0, 0, 6, 6],
      },
    }))
    return {
      animationDuration: 700,
      animationEasing: 'cubicOut',
      grid: { top: 20, right: 20, bottom: 28, left: 42 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: CHART_THEME.axis,
        borderWidth: 1,
        textStyle: { color: CHART_THEME.content, fontSize: 12 },
      },
      xAxis: {
        type: 'category',
        data: labels,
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
          type: 'bar',
          stack: 'waterfall',
          data: starts,
          itemStyle: { color: 'transparent', borderColor: 'transparent' },
          emphasis: { itemStyle: { color: 'transparent', borderColor: 'transparent' } },
        },
        {
          type: 'bar',
          stack: 'waterfall',
          data: waterfallBars,
        },
      ],
    }
  }

  if (block.content.chartType === 'treemap') {
    const treeData = chartRows.map((item, index) => ({
      name: toLabel(item.name as string | number | undefined, labels[index]),
      value: toNumber(item.value as string | number | undefined),
    }))
    return {
      animationDuration: 700,
      animationEasing: 'cubicOut',
      tooltip: {
        trigger: 'item',
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: CHART_THEME.axis,
        borderWidth: 1,
        textStyle: { color: CHART_THEME.content, fontSize: 12 },
      },
      series: [
        {
          type: 'treemap',
          roam: false,
          nodeClick: false,
          data: treeData,
          label: { color: CHART_THEME.content, fontSize: 12 },
          upperLabel: { show: false },
          breadcrumb: { show: false },
          color: [CHART_THEME.primary, CHART_THEME.primaryBar, CHART_THEME.danger, CHART_THEME.warning, CHART_THEME.orange],
          itemStyle: {
            borderColor: CHART_THEME.surface,
            borderWidth: 2,
            gapWidth: 2,
          },
        },
      ],
    }
  }

  if (block.content.chartType === 'scatter') {
    const xValues = chartRows.map((item, index) => item[xKey] ?? index)
    const isNumericX = xValues.every((value) => Number.isFinite(Number(value)))
    return {
      animationDuration: 700,
      animationEasing: 'cubicOut',
      grid: { top: 20, right: 20, bottom: 28, left: 42 },
      tooltip: {
        trigger: 'item',
        backgroundColor: CHART_TOOLTIP_BG,
        borderColor: CHART_THEME.axis,
        borderWidth: 1,
        textStyle: { color: CHART_THEME.content, fontSize: 12 },
      },
      xAxis: {
        type: isNumericX ? 'value' : 'category',
        data: isNumericX ? undefined : labels,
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
          type: 'scatter',
          symbolSize: 8,
          itemStyle: { color: CHART_THEME.primary },
          data: isNumericX
            ? xValues.map((xValue, index) => [toNumber(xValue as string | number | undefined), values[index]])
            : values,
        },
      ],
    }
  }

  const isLineLikeSeries = block.content.chartType === 'line' || block.content.chartType === 'area'
  const isEquityLikeSeries = EQUITY_SERIES_HINT_PATTERN.test(block.title) || EQUITY_SERIES_HINT_PATTERN.test(yKey)
  const shouldUseTightYAxis = isLineLikeSeries || isEquityLikeSeries
  const yAxisBounds = shouldUseTightYAxis ? getPaddedValueBounds(values) : null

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
        showSymbol: true,
        symbolSize: 4,
        lineStyle: { color: CHART_THEME.primary, width: 2.5 },
        itemStyle: { color: CHART_THEME.primary },
        areaStyle:
          block.content.chartType === 'area'
            ? {
                color: {
                  type: 'linear',
                  x: 0,
                  y: 0,
                  x2: 0,
                  y2: 1,
                  colorStops: [
                    { offset: 0, color: CHART_THEME.primaryArea },
                    { offset: 1, color: CHART_THEME.primaryAreaFade },
                  ],
                },
              }
            : undefined,
        data: values,
      },
    ],
  }
}

const isChartBlock = (block: AnalysisNotebookBlock): block is AnalysisNotebookChartBlock => block.kind === 'chart'
const isMetricBlock = (block: AnalysisNotebookBlock): block is AnalysisNotebookMetricBlock => block.kind === 'metric'
const isTableBlock = (block: AnalysisNotebookBlock): block is AnalysisNotebookTableBlock => block.kind === 'table'
const isRenderableDataBlock = (block: AnalysisNotebookBlock): block is AnalysisNotebookRenderableDataBlock =>
  isChartBlock(block) || isMetricBlock(block) || isTableBlock(block)

const isTextBlock = (
  block: AnalysisNotebookBlock,
): block is AnalysisNotebookTextBlock => block.kind === 'text'

const cleanSynthesisBody = (body: string): string => {
  const trimmed = body.trim()
  if (trimmed.startsWith('```')) {
    const fenceMatch = trimmed.match(/^```(?:json)?\s*([\s\S]*?)\s*```$/i)
    if (fenceMatch?.[1]) return fenceMatch[1].trim().replace(THINKING_TAG_PATTERN, '')
  }
  return trimmed.replace(THINKING_TAG_PATTERN, '')
}

type ParsedSection = { title: string; text: string; refs: string[] }

const toDomIdPart = (value: string): string => value.replace(/[^a-zA-Z0-9_-]/g, '-')
const toSynthesisAnchorId = (sectionId: string): string => `nb-syn-${toDomIdPart(sectionId)}`

const parseSectionsFromJsonBody = (body: string): ParsedSection[] | null => {
  const cleanedBody = cleanSynthesisBody(body)
  try {
    const parsed = JSON.parse(cleanedBody) as { sections?: unknown }
    if (!Array.isArray(parsed.sections)) return null
    return parsed.sections
      .filter(
        (section): section is { title?: unknown; text?: unknown; refs?: unknown } =>
          typeof section === 'object' && section !== null,
      )
      .map((section) => ({
        title: typeof section.title === 'string' ? section.title : 'Section',
        text: typeof section.text === 'string' ? section.text : '',
        refs: Array.isArray(section.refs) ? section.refs.filter((r): r is string => typeof r === 'string') : [],
      }))
      .filter((section) => section.text.trim().length > 0)
  } catch {
    return null
  }
}

const isSynthesisTextBlock = (block: AnalysisNotebookTextBlock): boolean =>
  FINAL_SYNTHESIS_TITLE_PATTERN.test(block.title) || parseSectionsFromJsonBody(block.content.body ?? '') !== null

const pickFinalSynthesisBlocks = (
  blocks: AnalysisNotebookBlock[],
): AnalysisNotebookTextBlock[] => {
  let lastRenderableDataIndex = -1
  blocks.forEach((block, index) => {
    if (isRenderableDataBlock(block)) lastRenderableDataIndex = index
  })

  if (lastRenderableDataIndex >= 0) {
    const trailingTextBlocks = blocks.slice(lastRenderableDataIndex + 1).filter(isTextBlock)
    if (trailingTextBlocks.length > 0) return trailingTextBlocks
  }

  // If the payload ends with renderable blocks (often charts appended in compile),
  // use the contiguous text run immediately before that suffix as final synthesis.
  let trailingRenderableStart = blocks.length
  while (trailingRenderableStart > 0 && isRenderableDataBlock(blocks[trailingRenderableStart - 1])) {
    trailingRenderableStart -= 1
  }
  if (trailingRenderableStart < blocks.length) {
    let textRunStart = trailingRenderableStart
    while (textRunStart > 0 && isTextBlock(blocks[textRunStart - 1])) {
      textRunStart -= 1
    }
    const synthesisTextRun = blocks.slice(textRunStart, trailingRenderableStart).filter(isTextBlock)
    if (synthesisTextRun.length > 0) return synthesisTextRun
  }

  const textBlocks = blocks.filter(isTextBlock)
  if (textBlocks.length === 0) return []

  for (let index = textBlocks.length - 1; index >= 0; index -= 1) {
    if (isSynthesisTextBlock(textBlocks[index])) return [textBlocks[index]]
  }

  return [textBlocks[textBlocks.length - 1]]
}

interface SynthesisSectionCardProps {
  section: SynthesisSection
  index: number
  hasMultipleSections: boolean
  refToTitle: Record<string, string>
  onRefClick: (ref: string) => void
  highlighted?: boolean
  children?: React.ReactNode
}

function SynthesisSectionCard({
  section,
  index,
  hasMultipleSections,
  refToTitle,
  onRefClick,
  highlighted = false,
  children,
}: SynthesisSectionCardProps) {
  const [refsOpen, setRefsOpen] = useState(false)
  const refsContainerRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!refsOpen) return undefined

    const handlePointerDown = (event: MouseEvent) => {
      const container = refsContainerRef.current
      if (!container) return
      if (event.target instanceof Node && !container.contains(event.target)) {
        setRefsOpen(false)
      }
    }

    document.addEventListener('mousedown', handlePointerDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
    }
  }, [refsOpen])

  return (
    <div
      className={joinClasses(
        'relative transition-colors duration-500',
        NOTEBOOK_CARD_BASE_CLASS,
        NOTEBOOK_CARD_TONE_CLASS.synthesis,
      )}
    >
      <div
        aria-hidden="true"
        className={joinClasses(
          'pointer-events-none absolute inset-0 rounded-2xl border border-primary/70 opacity-0 shadow-highlight transition-opacity duration-700',
          highlighted && 'opacity-100',
        )}
      />
      <div
        aria-hidden="true"
        className={joinClasses(
          'pointer-events-none absolute -inset-1 rounded-[1.1rem] bg-primary/10 opacity-0 blur-md transition-opacity duration-700',
          highlighted && 'opacity-100',
        )}
      />
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2">
          {hasMultipleSections ? (
            <span className="inline-flex min-w-5 items-center justify-center rounded-full border border-border-strong/90 bg-surface/80 px-1.5 py-0.5 text-[10px] font-semibold text-content-strong">
              {index + 1}
            </span>
          ) : null}
          <h4 className="text-sm font-semibold text-content">{formatBlockTitle(section.title)}</h4>
        </div>
      </div>
      <div className="mt-3 space-y-2 text-sm leading-7 text-content-strong">{renderMarkdownBody(section.text)}</div>
      {section.refs.length > 0 ? (
        <div className="mt-4">
          <div ref={refsContainerRef} className="relative inline-block">
            <button
              type="button"
              onClick={() => setRefsOpen((prev) => !prev)}
              aria-expanded={refsOpen}
              aria-controls={`refs-popover-${section.id}`}
              className="text-[11px] font-medium text-primary transition hover:text-primary-hover hover:underline focus-visible:underline"
            >
              {refsOpen ? 'Hide references' : `Show references (${section.refs.length})`}
            </button>
            {refsOpen ? (
              <div
                id={`refs-popover-${section.id}`}
                className="absolute left-0 top-full z-20 mt-2 w-max min-w-[14rem] max-w-[20rem] rounded-lg border border-border-strong bg-surface/95 shadow-lg"
              >
                <div className="max-h-44 overflow-y-auto p-2">
                  <div className="flex flex-col gap-1">
                    {section.refs.map((ref) => (
                      <button
                        key={ref}
                        type="button"
                        onClick={() => {
                          onRefClick(ref)
                          setRefsOpen(false)
                        }}
                        className="w-full rounded-md px-2 py-1 text-left text-xs text-content-secondary transition hover:bg-surface-subtle/80 hover:text-content"
                      >
                        {formatBlockTitle(refToTitle[ref] ?? ref)}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
      {children ? <div className="mt-5 space-y-3 border-t border-border-strong/60 pt-4">{children}</div> : null}
    </div>
  )
}

interface RenderableDataBlockCardProps {
  block: AnalysisNotebookRenderableDataBlock
  chartOptionsById: Record<string, EChartsOption>
  blockElementId: string
  tone?: NotebookCardTone
  highlighted?: boolean
}

function RenderableDataBlockCard({
  block,
  chartOptionsById,
  blockElementId,
  tone = 'evidence',
  highlighted = false,
}: RenderableDataBlockCardProps) {
  const blockMeta = getBlockMeta(block)
  return (
    <section id={blockElementId} className="scroll-mt-24">
      <div
        className={joinClasses(
          'relative transition-colors duration-500',
          NOTEBOOK_CARD_BASE_CLASS,
          NOTEBOOK_CARD_TONE_CLASS[tone],
        )}
      >
        <div
          aria-hidden="true"
          className={joinClasses(
            'pointer-events-none absolute inset-0 rounded-2xl border border-primary/70 opacity-0 shadow-highlight transition-opacity duration-700',
            highlighted && 'opacity-100',
          )}
        />
        <div
          aria-hidden="true"
          className={joinClasses(
            'pointer-events-none absolute -inset-1 rounded-[1.1rem] bg-primary/10 opacity-0 blur-md transition-opacity duration-700',
            highlighted && 'opacity-100',
          )}
        />
        <div className="flex items-start justify-between gap-3">
          <h4 className="text-sm font-semibold text-content">{formatBlockTitle(block.title)}</h4>
        </div>
        {blockMeta ? <p className="mt-1 text-[11px] uppercase tracking-[0.08em] text-content-muted">{blockMeta}</p> : null}
        <div className="mt-3">
        {block.kind === 'chart' ? (
          <div className="h-56">
            <ReactECharts option={chartOptionsById[block.id]} style={{ height: '100%', width: '100%' }} notMerge lazyUpdate />
          </div>
        ) : null}
        {block.kind === 'metric' ? (
          <div className="space-y-1">
            <p className="text-xs uppercase tracking-[0.08em] text-content-muted">{block.content.label}</p>
            <p className="text-2xl font-semibold text-content">{formatMetricValue(block)}</p>
          </div>
        ) : null}
        {block.kind === 'table' ? (
          <div className="overflow-x-auto rounded-lg border border-border/70">
            <table className="min-w-full text-left text-xs text-content-strong">
              <thead>
                <tr className="border-b border-border/80 bg-surface/70">
                  {(block.content.columns ?? []).map((column) => (
                    <th
                      key={column}
                      className="whitespace-nowrap px-3 py-2 font-semibold uppercase tracking-[0.08em] text-content-tertiary"
                    >
                      {toTitleLabel(column)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(block.content.rows ?? []).map((row, rowIndex) => (
                  <tr
                    key={`${block.id}-row-${rowIndex}`}
                    className="border-b border-border/60 last:border-b-0 odd:bg-surface/10 even:bg-surface/30"
                  >
                    {(block.content.columns ?? []).map((column) => (
                      <td
                        key={`${block.id}-${rowIndex}-${column}`}
                        className="max-w-[16rem] whitespace-nowrap px-3 py-2 font-mono text-[11px] text-content-strong"
                        title={String(row[column] ?? '-')}
                      >
                        {formatTableCell(row[column], column)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        </div>
      </div>
    </section>
  )
}

export function AnalysisNotebookView({ payload }: Props) {
  const renderableDataBlocks = useMemo(() => payload.blocks.filter(isRenderableDataBlock), [payload.blocks])
  const chartBlocks = useMemo(() => payload.blocks.filter(isChartBlock), [payload.blocks])
  const finalSynthesisBlocks = useMemo(() => pickFinalSynthesisBlocks(payload.blocks), [payload.blocks])
  const finalSynthesisSections = useMemo<SynthesisSection[]>(() => {
    const sections: SynthesisSection[] = []
    const seen = new Set<string>()

    finalSynthesisBlocks.forEach((block, blockIndex) => {
      const parsedSections = parseSectionsFromJsonBody(block.content.body ?? '')
      if (parsedSections?.length) {
        parsedSections.forEach((section, sectionIndex) => {
          const key = `${section.title}::${section.text}`
          if (seen.has(key)) return
          seen.add(key)
          sections.push({
            id: `${block.id}-json-${sectionIndex}`,
            title: section.title,
            text: section.text,
            refs: section.refs,
          })
        })
        return
      }

      const rawBody = (block.content.body ?? '').trim()
      if (!rawBody) return
      const key = `${block.title}::${rawBody}`
      if (seen.has(key)) return
      seen.add(key)
      sections.push({
        id: `${block.id}-body-${blockIndex}`,
        title: block.title,
        text: rawBody,
        refs: block.content.refs ?? [],
      })
    })

    return sections
  }, [finalSynthesisBlocks])
  const chartOptionsById = useMemo(
    () =>
      chartBlocks.reduce<Record<string, EChartsOption>>((acc, block) => {
        if (block.kind === 'chart') acc[block.id] = buildChartOption(block)
        return acc
      }, {}),
    [chartBlocks],
  )

  const refToTitle = useMemo(
    () =>
      renderableDataBlocks.reduce<Record<string, string>>((acc, block) => {
        if (block.dataRef) acc[block.dataRef] = formatBlockTitle(block.title)
        return acc
      }, {}),
    [renderableDataBlocks],
  )
  const renderableBlockByRef = useMemo(
    () =>
      renderableDataBlocks.reduce<Record<string, AnalysisNotebookRenderableDataBlock>>((acc, block) => {
        if (block.dataRef && !(block.dataRef in acc)) acc[block.dataRef] = block
        return acc
      }, {}),
    [renderableDataBlocks],
  )
  const { inlineBlocksBySectionId, consumedRenderableBlockIds, refToInlineAnchorId } = useMemo(() => {
    const seenRefs = new Set<string>()
    const consumedIds = new Set<string>()
    const sectionsToBlocks: Record<string, InlineRenderableBlock[]> = {}
    const inlineAnchorByRef: Record<string, string> = {}

    finalSynthesisSections.forEach((section) => {
      const addedInSection = new Set<string>()
      const inlineBlocks: InlineRenderableBlock[] = []

      section.refs.forEach((ref) => {
        if (seenRefs.has(ref) || addedInSection.has(ref)) return
        addedInSection.add(ref)
        const block = renderableBlockByRef[ref]
        if (!block) return

        const anchorId = `nb-inline-${toDomIdPart(section.id)}-${toDomIdPart(ref)}`
        inlineBlocks.push({ ref, block, anchorId })
        seenRefs.add(ref)
        consumedIds.add(block.id)

        if (!(ref in inlineAnchorByRef)) {
          inlineAnchorByRef[ref] = anchorId
        }
      })

      if (inlineBlocks.length > 0) {
        sectionsToBlocks[section.id] = inlineBlocks
      }
    })

    return {
      inlineBlocksBySectionId: sectionsToBlocks,
      consumedRenderableBlockIds: consumedIds,
      refToInlineAnchorId: inlineAnchorByRef,
    }
  }, [finalSynthesisSections, renderableBlockByRef])
  const remainingRenderableDataBlocks = useMemo(
    () => renderableDataBlocks.filter((block) => !consumedRenderableBlockIds.has(block.id)),
    [consumedRenderableBlockIds, renderableDataBlocks],
  )
  const remainingRenderableSections = useMemo(
    () => groupRenderableDataBlocks(remainingRenderableDataBlocks),
    [remainingRenderableDataBlocks],
  )
  const notebookIndexItems = useMemo<NotebookIndexItem[]>(
    () =>
      finalSynthesisSections.map((section) => ({
        id: section.id,
        title: formatBlockTitle(section.title),
        anchorId: toSynthesisAnchorId(section.id),
        references: (inlineBlocksBySectionId[section.id] ?? []).map(({ ref, block, anchorId }) => ({
          id: `${section.id}-${ref}`,
          title: formatBlockTitle(refToTitle[ref] ?? block.title),
          anchorId,
        })),
      })),
    [finalSynthesisSections, inlineBlocksBySectionId, refToTitle],
  )

  const hasContent = remainingRenderableDataBlocks.length > 0 || finalSynthesisSections.length > 0
  const [highlightedBlockId, setHighlightedBlockId] = useState<string | null>(null)
  const highlightTimeoutRef = useRef<number | null>(null)

  useEffect(
    () => () => {
      if (highlightTimeoutRef.current !== null) {
        window.clearTimeout(highlightTimeoutRef.current)
      }
    },
    [],
  )

  const scrollToAndHighlight = useCallback(
    (anchorId: string, blockPosition: ScrollLogicalPosition = 'center'): boolean => {
    const target = document.getElementById(anchorId)
    if (!target) return false
    target.scrollIntoView({ behavior: 'smooth', block: blockPosition, inline: 'nearest' })
    setHighlightedBlockId(anchorId)
    if (highlightTimeoutRef.current !== null) {
      window.clearTimeout(highlightTimeoutRef.current)
    }
    highlightTimeoutRef.current = window.setTimeout(() => {
      setHighlightedBlockId((currentId) => (currentId === anchorId ? null : currentId))
    }, 500)
    return true
    },
    [],
  )

  const handleRefClick = useCallback((ref: string) => {
    const inlineAnchorId = refToInlineAnchorId[ref]
    if (inlineAnchorId && scrollToAndHighlight(inlineAnchorId)) return

    const fallbackByRefId = `nb-ref-${ref}`
    if (scrollToAndHighlight(fallbackByRefId)) return

    const fallbackByBlockId = `nb-block-${ref}`
    scrollToAndHighlight(fallbackByBlockId)
  }, [refToInlineAnchorId, scrollToAndHighlight])

  const handleNotebookNavClick = useCallback(
    (
      event: React.MouseEvent<HTMLAnchorElement>,
      anchorId: string,
      blockPosition: ScrollLogicalPosition = 'center',
    ) => {
      event.preventDefault()
      scrollToAndHighlight(anchorId, blockPosition)
    },
    [scrollToAndHighlight],
  )

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_15rem]">
      <div className="space-y-8">
        {finalSynthesisSections.map((section, index) => (
          <section key={section.id} id={toSynthesisAnchorId(section.id)} className="scroll-mt-24 space-y-3">
            <SynthesisSectionCard
              section={section}
              index={index}
              hasMultipleSections={finalSynthesisSections.length > 1}
              refToTitle={refToTitle}
              onRefClick={handleRefClick}
              highlighted={highlightedBlockId === toSynthesisAnchorId(section.id)}
            >
              {(inlineBlocksBySectionId[section.id] ?? []).length > 0 ? (
                <div className="space-y-3">
                  <p className="text-[11px] font-medium uppercase tracking-[0.08em] text-content-tertiary">Referenced Outputs</p>
                  {(inlineBlocksBySectionId[section.id] ?? []).map(({ ref, block, anchorId }) => (
                    <RenderableDataBlockCard
                      key={`${section.id}-${ref}-${block.id}`}
                      block={block}
                      chartOptionsById={chartOptionsById}
                      blockElementId={anchorId}
                      tone="evidence"
                      highlighted={highlightedBlockId === anchorId}
                    />
                  ))}
                </div>
              ) : null}
            </SynthesisSectionCard>
          </section>
        ))}

        {remainingRenderableSections.length > 0 ? (
          <section className="space-y-3">
            <h3 className="text-sm font-semibold text-content-strong">Appendix Outputs</h3>
            <div className="space-y-3">
              {remainingRenderableSections.map((section) => {
                if (section.kind === 'metric-group') {
                  return (
                    <section key={section.id} id={`nb-block-${section.id}`} className="scroll-mt-24">
                      <div className={joinClasses(NOTEBOOK_CARD_BASE_CLASS, NOTEBOOK_CARD_TONE_CLASS.appendix)}>
                        <div className="flex items-start justify-between gap-3">
                          <h4 className="text-sm font-semibold text-content-strong">Metrics</h4>
                          <span className="inline-flex items-center rounded-full border border-border-strong/70 bg-surface/60 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-content-muted">
                            Metric Group
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] uppercase tracking-[0.08em] text-content-muted">
                          {section.metrics.length} metrics
                        </p>
                        <div className="mt-3 overflow-x-auto rounded-lg border border-border/70">
                          <table className="min-w-full table-fixed text-left text-xs text-content-strong">
                            <thead>
                              <tr className="border-b border-border/70 bg-surface/60">
                                <th className="whitespace-nowrap px-3 py-2 text-[11px] font-medium uppercase tracking-[0.06em] text-content-muted">
                                  Metric
                                </th>
                                <th className="whitespace-nowrap px-2 py-2 text-[11px] font-medium uppercase tracking-[0.06em] text-content-muted">
                                  Value
                                </th>
                                <th className="whitespace-nowrap border-l border-border/60 pl-4 pr-2 py-2 text-[11px] font-medium uppercase tracking-[0.06em] text-content-muted">
                                  Metric
                                </th>
                                <th className="whitespace-nowrap px-2 py-2 text-[11px] font-medium uppercase tracking-[0.06em] text-content-muted">
                                  Value
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              {Array.from({ length: Math.ceil(section.metrics.length / 2) }, (_, rowIndex) => {
                                const leftMetric = section.metrics[rowIndex * 2]
                                const rightMetric = section.metrics[rowIndex * 2 + 1]
                                return (
                                  <tr
                                    key={`${section.id}-metric-row-${rowIndex}`}
                                    className="border-b border-border/50 last:border-b-0 odd:bg-surface/10 even:bg-surface/25"
                                  >
                                    <td
                                      className="max-w-[16rem] whitespace-nowrap px-3 py-2 text-content-secondary"
                                      title={leftMetric.title || leftMetric.content.label}
                                    >
                                      {formatMetricName(leftMetric)}
                                    </td>
                                    <td
                                      className="max-w-[8rem] whitespace-nowrap px-2 py-2 font-mono text-[11px] text-content"
                                      title={String(leftMetric.content.value ?? '-')}
                                    >
                                      {formatMetricValue(leftMetric)}
                                    </td>
                                    <td
                                      className="max-w-[16rem] whitespace-nowrap border-l border-border/60 pl-4 pr-2 py-2 text-content-secondary"
                                      title={rightMetric ? rightMetric.title || rightMetric.content.label : ''}
                                    >
                                      {rightMetric ? formatMetricName(rightMetric) : '-'}
                                    </td>
                                    <td
                                      className="max-w-[8rem] whitespace-nowrap px-2 py-2 font-mono text-[11px] text-content"
                                      title={rightMetric ? String(rightMetric.content.value ?? '-') : ''}
                                    >
                                      {rightMetric ? formatMetricValue(rightMetric) : '-'}
                                    </td>
                                  </tr>
                                )
                              })}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    </section>
                  )
                }

                const block = section.block
                const blockAnchorId = block.dataRef ? `nb-ref-${block.dataRef}` : `nb-block-${block.id}`
                return (
                  <RenderableDataBlockCard
                    key={block.id}
                    block={block}
                    chartOptionsById={chartOptionsById}
                    blockElementId={blockAnchorId}
                    tone="appendix"
                    highlighted={highlightedBlockId === blockAnchorId}
                  />
                )
              })}
            </div>
          </section>
        ) : null}

        {!hasContent ? (
          <div className="rounded-xl border border-dashed border-border-strong/80 bg-surface/20 px-4 py-6 text-center text-sm text-content-tertiary">
            No notebook outputs are available yet.
          </div>
        ) : null}
      </div>

      {notebookIndexItems.length > 0 ? (
        <aside className="h-fit lg:sticky lg:top-4">
          <div className="rounded-2xl border border-border/80 bg-surface/30 p-3">
            <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-content-tertiary">On this notebook</p>
            <nav className="mt-3 max-h-[70vh] overflow-y-auto pr-1">
              <div className="space-y-3">
                {notebookIndexItems.map((item, sectionIndex) => (
                  <div key={item.id} className="space-y-1">
                    <a
                      href={`#${item.anchorId}`}
                      onClick={(event) => handleNotebookNavClick(event, item.anchorId, 'start')}
                      className="block text-xs font-medium text-content-strong transition hover:text-primary-hover"
                    >
                      {sectionIndex + 1}. {item.title}
                    </a>
                    {item.references.length > 0 ? (
                      <div className="space-y-1 pl-3">
                        {item.references.map((reference) => (
                          <a
                            key={reference.id}
                            href={`#${reference.anchorId}`}
                            onClick={(event) => handleNotebookNavClick(event, reference.anchorId)}
                            className="block text-[11px] text-content-tertiary transition hover:text-primary-hover"
                          >
                            {reference.title}
                          </a>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            </nav>
          </div>
        </aside>
      ) : null}
    </div>
  )
}
