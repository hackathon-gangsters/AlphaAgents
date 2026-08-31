export type EvidenceSourceKind = 'external' | 'analysis'

const SOURCE_ALIASES: Record<string, string> = {
  'yahoo finance via yfinance': 'Yahoo Finance',
  'fred (federal reserve economic data) api': 'FRED',
  yfinance: 'Yahoo Finance',
}

const SOURCE_BY_REFERENCE: Array<[RegExp, string]> = [
  [/^(fundamental|market)_/, 'Yahoo Finance'],
  [/^macro_/, 'FRED'],
  [/^news_/, 'News'],
  [/^sentiment_/, 'Market sentiment'],
  [/^(performance|risk|robustness|experiment)\./, 'Backtest results'],
  [/^diagnostics\./, 'Selection analysis'],
]

const FIELD_LABELS: Record<string, string> = {
  revenue_yoy_growth_pct: 'Revenue growth (YoY)',
  gross_margin_ttm_pct: 'Gross margin (TTM)',
  gross_margin_latest_q_pct: 'Gross margin (latest quarter)',
  operating_margin_ttm_pct: 'Operating margin (TTM)',
  operating_margin_latest_q_pct: 'Operating margin (latest quarter)',
  net_margin_ttm_pct: 'Net margin (TTM)',
  net_margin_latest_q_pct: 'Net margin (latest quarter)',
  free_cash_flow: 'Free cash flow',
  trailing_pe: 'Trailing P/E',
  forward_pe: 'Forward P/E',
  enterprise_to_ebitda: 'EV / EBITDA',
  price_to_sales: 'Price / sales',
  price_to_book: 'Price / book',
  debt_to_equity: 'Debt to equity',
  observation_end_date: 'Data through',
}

const SOURCE_FIELDS = new Set(['source', 'provider', 'url', 'source_url', 'link', 'currency', 'ticker', 'symbol', 'status'])

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value)
    return url.protocol === 'http:' || url.protocol === 'https:'
  } catch {
    return false
  }
}

export function sourceLabel(data: unknown, sourceHint?: string): string {
  if (isRecord(data)) {
    for (const key of ['source', 'provider']) {
      const value = data[key]
      if (typeof value === 'string' && value.trim()) return normalizeSource(value)
    }
    for (const key of ['url', 'source_url', 'link']) {
      const value = data[key]
      if (typeof value === 'string' && isHttpUrl(value)) return new URL(value).hostname.replace(/^www\./, '')
    }
  }
  if (sourceHint) return sourceHint
  return 'Data'
}

export function sourceHintForReference(reference: string): string | undefined {
  return SOURCE_BY_REFERENCE.find(([pattern]) => pattern.test(reference))?.[1]
}

export function sourceKind(label: string): EvidenceSourceKind {
  return ['Backtest results', 'Selection analysis', 'Market sentiment', 'Data'].includes(label) ? 'analysis' : 'external'
}

export function evidenceContextLabel(reference: string, type?: string): string {
  if (reference.startsWith('fundamental_')) return 'Company financials'
  if (reference.startsWith('market_')) return 'Market data'
  if (reference.startsWith('macro_')) return 'Economic data'
  if (reference.startsWith('news_')) return 'News coverage'
  if (reference.startsWith('sentiment_')) return 'Sentiment data'
  if (reference.startsWith('performance.')) return 'Performance analysis'
  if (reference.startsWith('risk.')) return 'Risk analysis'
  if (reference.startsWith('robustness.')) return 'Robustness analysis'
  if (reference.startsWith('diagnostics.')) return 'Selection analysis'
  if (type === 'metric_card') return 'Calculated result'
  return 'Supporting data'
}

export function evidenceTitle(reference: string, fallback = 'Data trend'): string {
  const titles: Array<[RegExp, string]> = [
    [/^performance\.cumulative_returns$/, 'Cumulative return'],
    [/^performance\.rolling\./, 'Rolling performance'],
    [/^performance\.attribution\./, 'Return attribution'],
    [/^performance\.concentration\./, 'Exposure concentration'],
    [/^risk\.drawdown_series$/, 'Drawdown over time'],
    [/^risk\.worst_periods\./, 'Worst periods'],
    [/^robustness\.variants$/, 'Parameter sensitivity'],
    [/^robustness\.subperiods$/, 'Market-period stability'],
    [/^robustness\.execution_assumptions$/, 'Execution sensitivity'],
    [/^robustness\.parameter_comparison\./, 'Parameter comparison'],
    [/^robustness\.execution_comparison\./, 'Execution sensitivity'],
  ]
  return titles.find(([pattern]) => pattern.test(reference))?.[1] ?? fallback
}

export function evidenceFieldLabel(key: string): string {
  if (FIELD_LABELS[key]) return FIELD_LABELS[key]
  const words = key
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/[._-]+/g, ' ')
    .split(' ')
    .filter(Boolean)
    .map((word) => {
      const lower = word.toLowerCase()
      if (lower === 'yoy') return 'YoY'
      if (lower === 'ttm') return 'TTM'
      if (lower === 'pe') return 'P/E'
      if (lower === 'ev') return 'EV'
      if (['ebitda', 'eps', 'fcf', 'cagr', 'roi', 'roa', 'roe'].includes(lower)) return lower.toUpperCase()
      if (lower === 'pct' || lower === 'percent') return ''
      if (lower === 'q') return 'quarter'
      return `${word[0]?.toUpperCase() ?? ''}${word.slice(1)}`
    })
    .filter(Boolean)
  return words.join(' ')
}

export function isSourceField(key: string): boolean {
  return SOURCE_FIELDS.has(key)
}

export function formatEvidenceValue(key: string, value: string | number | boolean | null): string {
  if (value === null) return 'Not provided'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'string') {
    if (/(date|published_at|fetched_at|observed_at)$/i.test(key) && /^\d{4}-\d{2}-\d{2}/.test(value)) {
      const parsed = new Date(`${value.slice(0, 10)}T00:00:00`)
      if (!Number.isNaN(parsed.getTime())) return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' }).format(parsed)
    }
    return value
  }
  if (!Number.isFinite(value)) return String(value)
  if (/(pct|percent|margin|yield|return|growth|drawdown|volatility|win_rate)/i.test(key)) return `${value.toFixed(2)}%`
  if (/(bps|basis_points)/i.test(key)) return `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(value)} bp`
  if (Math.abs(value) >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`
  if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`
  if (Math.abs(value) >= 1_000) return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value)
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 }).format(value)
}

export function friendlyToolLabel(name: string): string | null {
  const labels: Record<string, string> = {
    get_company_overview: 'Loaded company overview',
    get_income_statement: 'Loaded income statement',
    get_balance_sheet: 'Loaded balance sheet',
    get_cash_flow: 'Loaded cash flow statement',
    get_derived_fundamentals: 'Calculated financial ratios',
    get_market_snapshot: 'Loaded market snapshot',
    calculate_market_metrics: 'Calculated market metrics',
    get_economic_series: 'Loaded economic series',
    search_macro_series: 'Searched economic series',
    get_macro_releases: 'Loaded economic releases',
    get_derived_macro_measures: 'Calculated macro measures',
    get_news: 'Loaded company news',
    get_global_news: 'Loaded market news',
    search_news: 'Searched news coverage',
    get_stocktwits_messages: 'Loaded Stocktwits discussion',
    get_reddit_posts: 'Loaded Reddit discussion',
    get_sentiment_metrics: 'Calculated sentiment metrics',
    calculate_attribution: 'Calculated return attribution',
    calculate_rolling_performance: 'Calculated rolling performance',
    calculate_concentration: 'Calculated exposure concentration',
    calculate_drawdown_episodes: 'Reviewed drawdown episodes',
    calculate_tail_metrics: 'Calculated tail-risk metrics',
    calculate_worst_periods: 'Reviewed worst periods',
    compare_parameter_variants: 'Compared parameter variants',
    compare_subperiods: 'Compared market periods',
    compare_execution_assumptions: 'Compared execution assumptions',
  }
  return labels[name] ?? null
}

function normalizeSource(value: string): string {
  const normalized = value.trim()
  return SOURCE_ALIASES[normalized.toLowerCase()] ?? normalized
}
