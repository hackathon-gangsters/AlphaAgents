export type FillTiming = 'same_day_close' | 'next_day_open'

export interface StrategyConfig {
  universe: string
  universeSymbols?: string[]
  startDate: string
  endDate: string
  entryRule: string
  exitRule: string
  positionSizing: string
  maxPositions: number
  fillTiming: FillTiming
  tradingFeePct?: number
  generatedCode?: string
}
