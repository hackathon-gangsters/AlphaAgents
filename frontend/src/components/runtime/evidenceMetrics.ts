import type { WorkflowToolCall } from '@/api/runtimeWorkflowTypes'
import { parseJsonLikeText } from '@/utils/structuredText'

export interface NumericEvidence {
  id: string
  label: string
  value: number
  percent: boolean
  priority: number
}

const USEFUL_NUMERIC_KEYS = new Set([
  'close',
  'daily_change_pct',
  'high_52w',
  'low_52w',
  'observation_count',
  'annualized_pct',
  'pct',
  'value',
  'price_vs_average_pct',
  'average_volume_change_pct',
  'total_return_pct',
  'max_drawdown_pct',
  'sharpe_ratio',
  'win_rate_pct',
  'num_trades',
])

const KEY_PRIORITY: Record<string, number> = {
  close: 0,
  daily_change_pct: 1,
  annualized_pct: 2,
  pct: 3,
  total_return_pct: 4,
  max_drawdown_pct: 5,
  sharpe_ratio: 6,
  high_52w: 7,
  low_52w: 8,
  average_volume_change_pct: 9,
  price_vs_average_pct: 10,
  value: 11,
  win_rate_pct: 12,
  num_trades: 13,
  observation_count: 14,
}

function titleCase(value: string): string {
  return value
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (character) => character.toUpperCase())
}

function evidenceLabel(path: string[]): string {
  const key = path.at(-1) ?? 'value'
  const parent = path.at(-2) ?? ''

  if (key === 'close') return 'Current price'
  if (key === 'daily_change_pct') return 'Daily change'
  if (key === 'high_52w') return '52-week high'
  if (key === 'low_52w') return '52-week low'
  if (key === 'annualized_pct' && parent === 'realized_volatility') return 'Realized volatility'
  if (key === 'pct' && parent === 'max_drawdown') return 'Max drawdown'
  if (key === 'average_volume_change_pct') return 'Volume trend'
  if (key === 'price_vs_average_pct') return `${titleCase(parent)} distance`
  if (key === 'value' && /^ma_\d+$/.test(parent)) return titleCase(parent)
  if (key === 'num_trades') return 'Trades'
  if (key === 'observation_count') return 'Observations'
  return titleCase(key)
}

function collectNumericEvidence(
  value: unknown,
  path: string[] = [],
  output: NumericEvidence[] = [],
): NumericEvidence[] {
  if (typeof value === 'number' && Number.isFinite(value)) {
    const key = path.at(-1) ?? ''
    const parent = path.at(-2) ?? ''
    const usefulMovingAverage = key === 'value' && /^ma_\d+$/.test(parent)

    if (USEFUL_NUMERIC_KEYS.has(key) && (key !== 'value' || usefulMovingAverage)) {
      output.push({
        id: path.join('.'),
        label: evidenceLabel(path),
        value,
        percent: key.includes('pct'),
        priority: KEY_PRIORITY[key] ?? 99,
      })
    }
    return output
  }

  if (Array.isArray(value)) {
    value.forEach((item, index) => collectNumericEvidence(item, [...path, String(index)], output))
    return output
  }

  if (typeof value === 'object' && value !== null) {
    Object.entries(value).forEach(([key, item]) => collectNumericEvidence(item, [...path, key], output))
  }

  return output
}

export function extractEvidenceMetrics(tools: WorkflowToolCall[]): NumericEvidence[] {
  const seen = new Set<string>()
  return tools
    .flatMap((tool) => collectNumericEvidence(parseJsonLikeText(tool.result)))
    .sort((left, right) => left.priority - right.priority)
    .filter((metric) => {
      if (seen.has(metric.label)) return false
      seen.add(metric.label)
      return true
    })
}

export function formatEvidenceValue(metric: NumericEvidence): string {
  if (metric.percent) return `${metric.value.toFixed(2)}%`

  const isPrice = metric.label.toLowerCase().includes('price')
    || metric.label.startsWith('52-week')
    || /^MA \d+$/.test(metric.label)
  if (isPrice) {
    return metric.value.toLocaleString(undefined, { style: 'currency', currency: 'USD' })
  }

  return metric.value.toLocaleString(undefined, { maximumFractionDigits: 2 })
}
