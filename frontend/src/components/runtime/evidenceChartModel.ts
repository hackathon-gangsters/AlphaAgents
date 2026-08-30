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

function humanize(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/[._-]+/g, ' ')
    .replace(/^./, (character) => character.toUpperCase())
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
  const resolvedKind = kind ?? (looksSequential(labelKey, labels) ? 'line' : 'bar')
  const indexes = sampleIndexes(rows.length, resolvedKind === 'bar' ? MAX_BAR_POINTS : MAX_LINE_POINTS)
  return {
    kind: resolvedKind,
    title,
    labels: indexes.map((index) => labels[index] ?? String(index + 1)),
    series: numericKeys.map((key) => ({
      name: humanize(key),
      values: indexes.map((index) => finiteNumber(flattened[index]?.[key])),
    })),
  }
}

function metricFamily(key: string): string | null {
  const normalized = key.toLowerCase()
  if (/pct|percent|return|growth|margin|yield|drawdown|volatility/.test(normalized)) return 'Percentage comparison'
  if (/price|open|close|high|low/.test(normalized)) return 'Price comparison'
  if (/ratio|multiple|beta|sharpe|sortino|calmar|profit_factor|p[eb]_/.test(normalized)) return 'Ratio comparison'
  if (/volume|count|trades|observations|employees/.test(normalized)) return 'Count comparison'
  if (/days|months|years|duration|holding/.test(normalized)) return 'Duration comparison'
  if (/revenue|income|cash|capital|assets|debt|value|cost/.test(normalized)) return 'Value comparison'
  return null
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

  let selected = entries
  let resolvedTitle = title
  if (!kind) {
    const groups = new Map<string, typeof entries>()
    for (const entry of entries) {
      const family = metricFamily(entry.key)
      if (!family) continue
      groups.set(family, [...(groups.get(family) ?? []), entry])
    }
    const best = [...groups.entries()]
      .filter(([, group]) => group.length >= 2)
      .sort((left, right) => right[1].length - left[1].length)[0]
    if (!best) return null
    resolvedTitle = best[0]
    selected = best[1]
  }

  selected = selected.slice(0, MAX_BAR_POINTS)
  return {
    kind: kind ?? 'bar',
    title: resolvedTitle,
    labels: selected.map((entry) => humanize(entry.key)),
    series: [{ name: 'Value', values: selected.map((entry) => entry.number) }],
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
    const resolvedKind = kind ?? 'line'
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
): void {
  if (depth > 3) return
  const title = humanize(path.at(-1) ?? 'Evidence trend')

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
    collectCandidates(item, kind, [...path, key], depth + 1, candidates)
  }
}

export function buildEvidenceChartModel(
  value: unknown,
  type?: string,
): EvidenceChartModel | null {
  const kind = preferredKind(type)
  if (kind === null) return null
  const candidates: ChartCandidate[] = []
  collectCandidates(value, kind, [], 0, candidates)
  return candidates.sort((left, right) => right.score - left.score)[0]?.model ?? null
}
