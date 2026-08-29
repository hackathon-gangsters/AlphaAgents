export const CHART_THEME = {
  axis: '#cbd5e1',
  grid: '#e2e8f0',
  label: '#475569',
  content: '#0f172a',
  muted: '#94a3b8',
  tooltipBackground: '#ffffff',
  primary: '#2563eb',
  primaryHover: '#1d4ed8',
  primaryArea: 'rgba(37,99,235,0.35)',
  primaryAreaSoft: 'rgba(37,99,235,0.22)',
  primaryAreaFade: 'rgba(37,99,235,0.03)',
  primaryBar: '#0ea5e9',
  danger: '#fb7185',
  dangerArea: 'rgba(251,113,133,0.35)',
  dangerAreaFade: 'rgba(251,113,133,0.03)',
  warning: '#f59e0b',
  orange: '#f97316',
  violet: '#a78bfa',
  violetArea: 'rgba(167,139,250,0.35)',
  violetAreaFade: 'rgba(167,139,250,0.03)',
  surface: '#ffffff',
  overlay: 'rgba(15,23,42,0.5)',
  overlaySubtle: 'rgba(100,116,139,0.18)',
} as const

export const CHART_AXIS_LABEL = {
  fill: CHART_THEME.label,
  fontSize: 12,
} as const

export const CHART_SERIES_COLORS = [
  CHART_THEME.primary,
  CHART_THEME.primaryBar,
  CHART_THEME.danger,
  CHART_THEME.warning,
  CHART_THEME.orange,
] as const
