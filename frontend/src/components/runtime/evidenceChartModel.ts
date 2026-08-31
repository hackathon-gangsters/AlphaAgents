import { evidenceFieldLabel, evidenceTitle } from './evidencePresentation'

export type EvidenceChartKind = 'line' | 'area' | 'bar'

export interface EvidenceChartSeries {
  name: string
  values: Array<number | null>
}

export interface EvidenceChartModel {
  kind: EvidenceChartKind
  title: string
  labels: string[]
  series: EvidenceChartSeries[]
  unit?: 'percent'
}

const MAX_LINE_POINTS = 80
const MAX_BAR_POINTS = 24
const MAX_SERIES = 4
const LABEL_KEYS = [
  'date',
  'timestamp',
  'time',
  'period',
  'year',
  'label',
  'name',
  'symbol',
  'category',
  'variant_id',
  'subperiod_id',
  'parameter_set_id',
  'run_id',
]

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function chartUnit(keys: string[]): EvidenceChartModel['unit'] {
  return keys.length > 0 && keys.every((key) => /(pct|percent|margin|yield|return|growth|drawdown|volatility)/i.test(key))
    ? 'percent'
    : undefined
}

function preferredKind(type?: string): EvidenceChartKind | null | undefined {
  if (type === 'line_chart') return 'line'
  if (type === 'area_chart') return 'area'
  if (type === 'bar_chart') return 'bar'
  if (type === 'metric_card' || type === 'table') return null
  return undefined
}

function sampleIndexes(length: number, maximum: number): number[] {
  if (length <= maximum) return Array.from({ length }, (_, index) => index)
  return Array.from({ length: maximum }, (_, index) => (
    Math.round((index * (length - 1)) / (maximum - 1))
  ))
}

function scalarLabel(value: unknown, fallback: string): string {
  if (typeof value === 'string' || typeof value === 'number') return String(value)
  return fallback
}

function robustnessChart(value: unknown, reference: string): EvidenceChartModel | null {
  if (!['robustness.variants', 'robustness.subperiods', 'robustness.execution_assumptions'].includes(reference)
    || !Array.isArray(value) || value.length === 0 || !value.every(isRecord)) return null
  const labels = value.map((row, index) => {
    if (reference === 'robustness.subperiods') {
      const start = scalarLabel(row.start_date, '')
      const end = scalarLabel(row.end_date, '')
      if (start && end) return `${start} → ${end}`
    }
    return scalarLabel(row.variant_id ?? row.subperiod_id, `Run ${index + 1}`)
  })
  const metric = (row: Record<string, unknown>, name: string) => (
    isRecord(row.metrics) ? finiteNumber(row.metrics[name]) : null
  )
  const returns = value.map((row) => metric(row, 'total_return_pct'))
  const drawdowns = value.map((row) => metric(row, 'max_drawdown_pct'))
  if (returns.every((item) => item === null) && drawdowns.every((item) => item === null)) return null
  return {
    kind: 'bar',
    title: evidenceTitle(reference),
    labels,
    series: [
      { name: 'Total return', values: returns },
      { name: 'Max drawdown', values: drawdowns },
    ],
    unit: 'percent',
  }
}

function numericFields(record: Record<string, unknown>, prefix = '', depth = 0): Record<string, number> {
  const result: Record<string, number> = {}
  for (const [key, value] of Object.entries(record)) {
    const path = prefix ? `${prefix}.${key}` : key
    const number = finiteNumber(value)
    if (number !== null) {
      result[path] = number
    } else if (depth < 1 && isRecord(value)) {
      Object.assign(result, numericFields(value, path, depth + 1))
    }
  }
  return result
}

function labelKeyForRows(rows: Record<string, unknown>[]): string | undefined {
  const keys = [...new Set(rows.flatMap((row) => Object.keys(row)))]
  return LABEL_KEYS.find((candidate) => (
    keys.includes(candidate)
    && rows.filter((row) => ['string', 'number'].includes(typeof row[candidate])).length >= Math.ceil(rows.length * 0.6)
  )) ?? keys.find((key) => (
    rows.filter((row) => typeof row[key] === 'string').length >= Math.ceil(rows.length * 0.8)
  ))
}

function looksSequential(labelKey: string | undefined, labels: string[]): boolean {
  if (labelKey && /date|time|period|year/i.test(labelKey)) return true
  return labels.filter((label) => /^\d{4}(?:[-/]\d{1,2})?/.test(label)).length >= Math.ceil(labels.length * 0.7)
}

function chartFromRows(
  rows: Record<string, unknown>[],
  kind: EvidenceChartKind | undefined,
  title: string,
): EvidenceChartModel | null {
  if (rows.length < 2) return null
  const labelKey = labelKeyForRows(rows)
  const flattened = rows.map((row) => numericFields(row))
  const numericKeys = [...new Set(flattened.flatMap((row) => Object.keys(row)))]
    .filter((key) => key !== labelKey)
    .filter((key) => flattened.filter((row) => row[key] !== undefined).length >= Math.ceil(rows.length * 0.6))
    .slice(0, MAX_SERIES)
  if (numericKeys.length === 0) return null

  const labels = rows.map((row, index) => scalarLabel(labelKey ? row[labelKey] : undefined, String(index + 1)))
  if (!kind && !looksSequential(labelKey, labels)) return null
  const resolvedKind = kind ?? 'line'
  const indexes = kind !== undefined && resolvedKind !== 'bar'
    ? Array.from({ length: rows.length }, (_, index) => index)
    : sampleIndexes(rows.length, resolvedKind === 'bar' ? MAX_BAR_POINTS : MAX_LINE_POINTS)
  return {
    kind: resolvedKind,
    title,
    labels: indexes.map((index) => labels[index] ?? String(index + 1)),
    series: numericKeys.map((key) => ({
      name: evidenceFieldLabel(key),
      values: indexes.map((index) => finiteNumber(flattened[index]?.[key])),
    })),
    unit: chartUnit(numericKeys),
  }
}

function chartFromNumericRecord(
  value: Record<string, unknown>,
  kind: EvidenceChartKind | undefined,
  title: string,
): EvidenceChartModel | null {
  const entries = Object.entries(value).flatMap(([key, item]) => {
    const number = finiteNumber(item)
    return number === null ? [] : [{ key, number }]
  })
  if (entries.length < 2) return null

  if (!kind) return null
  const selected = entries.slice(0, MAX_BAR_POINTS)
  return {
    kind,
    title,
    labels: selected.map((entry) => evidenceFieldLabel(entry.key)),
    series: [{ name: 'Value', values: selected.map((entry) => entry.number) }],
    unit: chartUnit(selected.map((entry) => entry.key)),
  }
}

function chartFromArray(
  value: unknown[],
  kind: EvidenceChartKind | undefined,
  title: string,
): EvidenceChartModel | null {
  if (value.length < 2) return null
  const numbers = value.map(finiteNumber)
  if (numbers.every((number) => number !== null)) {
    if (!kind) return null
    const resolvedKind = kind
    const indexes = sampleIndexes(value.length, resolvedKind === 'bar' ? MAX_BAR_POINTS : MAX_LINE_POINTS)
    return {
      kind: resolvedKind,
      title,
      labels: indexes.map((index) => String(index + 1)),
      series: [{ name: 'Value', values: indexes.map((index) => numbers[index] ?? null) }],
    }
  }

  if (!value.every(isRecord)) return null
  return chartFromRows(value, kind, title)
}

interface ChartCandidate {
  model: EvidenceChartModel
  score: number
}

function collectCandidates(
  value: unknown,
  kind: EvidenceChartKind | undefined,
  path: string[],
  depth: number,
  candidates: ChartCandidate[],
  fallbackTitle: string,
): void {
  if (depth > 3) return
  const title = path.length > 0 ? evidenceFieldLabel(path.at(-1) ?? 'Data trend') : fallbackTitle

  if (Array.isArray(value)) {
    const model = chartFromArray(value, kind, title)
    if (model) candidates.push({ model, score: model.labels.length * model.series.length })
    return
  }
  if (!isRecord(value)) return

  const direct = chartFromNumericRecord(value, kind, title)
  if (direct) candidates.push({ model: direct, score: direct.labels.length * direct.series.length })

  for (const [key, item] of Object.entries(value)) {
    if (!Array.isArray(item) && !isRecord(item)) continue
    collectCandidates(item, kind, [...path, key], depth + 1, candidates, fallbackTitle)
  }
}

export function buildEvidenceChartModel(
  value: unknown,
  type?: string,
  reference = '',
): EvidenceChartModel | null {
  const kind = preferredKind(type)
  if (kind === null) return null
  const specialized = robustnessChart(value, reference)
  if (specialized) return specialized
  const candidates: ChartCandidate[] = []
  collectCandidates(value, kind, [], 0, candidates, evidenceTitle(reference))
  const model = candidates.sort((left, right) => right.score - left.score)[0]?.model ?? null
  if (model && reference === 'risk.drawdown_series') {
    return {
      ...model,
      unit: 'percent',
      series: model.series.map((series) => ({
        ...series,
        values: series.values.map((item) => item === null ? null : item * 100),
      })),
    }
  }
  return model
}
