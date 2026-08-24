import type { ChatAdapter, ChatRequest, ChatResponse } from '@/types/api'
import type { ChartPoint } from '@/types/artifact'

const wait = async (ms: number): Promise<void> => {
  await new Promise((resolve) => setTimeout(resolve, ms))
}

const makeSeries = (start: number, drift: number, points = 12): ChartPoint[] => {
  let current = start
  return Array.from({ length: points }, (_, index) => {
    const noise = (Math.random() - 0.5) * drift * 0.7
    current = Math.max(current + drift + noise, 0.5)
    return { label: `M${index + 1}`, value: Number(current.toFixed(2)) }
  })
}

const buildMockExplorePayload = (prompt: string): Record<string, unknown> => ({
  metrics: [
    { label: 'Company Group', value: /fintech/i.test(prompt) ? 'US Fintech' : 'US Tech' },
    { label: 'Rows', value: '1.8M' },
    { label: 'Companies', value: '120' },
    { label: 'Missingness', value: '<1%' },
  ],
  priceTrend: makeSeries(100, 1.6),
  returnsDistribution: [
    { label: '-4%', value: 2 },
    { label: '-2%', value: 7 },
    { label: '0%', value: 13 },
    { label: '2%', value: 8 },
    { label: '4%', value: 3 },
  ],
  volatilitySeries: makeSeries(14, 0.2),
  topMovers: [
    { symbol: 'AAPL', returnPct: 184.5 },
    { symbol: 'MSFT', returnPct: 169.1 },
    { symbol: 'NFLX', returnPct: 214.4 },
    { symbol: 'INTC', returnPct: -11.3 },
  ],
})

const buildMockBacktestPayload = (): Record<string, unknown> => ({
  metrics: {
    total_return_pct: 42.8,
    cagr_pct: 9.2,
    max_drawdown_pct: -12.4,
    sharpe_ratio: 1.31,
    win_rate_pct: 57.6,
    trade_count: 84,
  },
  equity_curve: [
    { label: '2019-01', value: 100000 },
    { label: '2019-07', value: 105300 },
    { label: '2020-01', value: 110250 },
    { label: '2020-07', value: 106400 },
    { label: '2021-01', value: 118900 },
    { label: '2021-07', value: 124800 },
    { label: '2022-01', value: 129250 },
    { label: '2022-07', value: 121700 },
    { label: '2023-01', value: 133100 },
    { label: '2023-07', value: 138550 },
    { label: '2024-01', value: 145900 },
    { label: '2024-12', value: 142800 },
  ] as ChartPoint[],
  drawdown_series: [
    { label: '2019-01', value: 0 },
    { label: '2019-07', value: -1.8 },
    { label: '2020-01', value: -3.2 },
    { label: '2020-07', value: -11.7 },
    { label: '2021-01', value: -4.3 },
    { label: '2021-07', value: -2.1 },
    { label: '2022-01', value: -6.8 },
    { label: '2022-07', value: -12.4 },
    { label: '2023-01', value: -5.2 },
    { label: '2023-07', value: -2.6 },
    { label: '2024-01', value: -1.4 },
    { label: '2024-12', value: -4.1 },
  ] as ChartPoint[],
  trades: [
    {
      symbol: 'NVDA',
      side: 'long',
      entry_date: '2024-01-15',
      exit_date: '2024-03-05',
      entry_price: 515.2,
      exit_price: 618.6,
      pnl_pct: 20.07,
      holding_days: 50,
    },
    {
      symbol: 'MSFT',
      side: 'short',
      entry_date: '2024-04-03',
      exit_date: '2024-05-20',
      entry_price: 403.8,
      exit_price: 435.1,
      pnl_pct: 7.75,
      holding_days: 47,
    },
    {
      symbol: 'AAPL',
      side: 'long',
      entry_date: '2024-07-08',
      exit_date: '2024-09-16',
      entry_price: 222.4,
      exit_price: 207.2,
      pnl_pct: -6.83,
      holding_days: 70,
    },
  ],
  strategy_config: {
    universe: ['AAPL', 'MSFT', 'NVDA', 'AMZN', 'META'],
    start_date: '2019-01-01',
    end_date: '2024-12-31',
    entry_rule: 'Buy on 52-week breakout with positive 20-day momentum.',
    exit_rule: 'Sell on 8% stop loss or 2R take-profit, whichever comes first.',
    position_sizing: 'equal_weight',
    max_positions: 8,
    fill_timing: 'next_day_open',
    trading_fee_pct: 0.001,
    generated_code:
      'def generate_signals(data): ...',
  },
  explanation: [
    'Strategy outperforms during persistent uptrends but gives back gains in sharp reversals.',
    'Most drawdowns cluster around macro-volatility regimes with elevated gap risk.',
    'Win rate remains stable, while return dispersion is driven by a small set of trend captures.',
  ],
})

const buildMockAnalysisNotebookPayload = (prompt: string): Record<string, unknown> => {
  const requestsCovariance = /covariance|correlation/i.test(prompt)

  return {
    blocks: [
      {
        id: 'blk_backtest_001',
        kind: 'backtest',
        title: 'Validated Backtest Baseline',
        sourceTool: 'run_backtest',
        dataRef: 'run_20260228_001',
        rationale: 'Use validated run output as the diagnostics ground truth.',
        createdAt: '2026-02-28T10:00:00Z',
        content: {
          runId: 'run_20260228_001',
          strategy: 'Momentum breakout with risk-managed exits',
          metrics: [
            { label: 'total_return_pct', value: '42.80' },
            { label: 'max_drawdown_pct', value: '-12.40' },
            { label: 'sharpe_ratio', value: '1.31' },
          ],
        },
      },
      {
        id: 'blk_text_001',
        kind: 'text',
        title: 'Hypothesis',
        sourceTool: 'save_to_report',
        rationale: 'Frame the question before running diagnostics.',
        createdAt: '2026-02-28T10:01:00Z',
        content: {
          body: requestsCovariance
            ? 'Investigate whether return co-movement concentrates among mega-cap tech names.'
            : 'Investigate whether drawdown clusters are explained by changing volatility regimes.',
        },
      },
      {
        id: 'blk_metric_001',
        kind: 'metric',
        title: 'Primary Metric',
        sourceTool: 'run_python',
        dataRef: 'metric_rolling_vol_01',
        rationale: 'Quantify current market stress before cross-sectional analysis.',
        createdAt: '2026-02-28T10:02:00Z',
        content: {
          label: 'Latest 60d Annualized Volatility',
          value: '21.4%',
        },
      },
      {
        id: 'blk_table_001',
        kind: 'table',
        title: requestsCovariance ? 'Correlation Matrix (Sample)' : 'Regime Summary',
        sourceTool: 'run_python',
        dataRef: requestsCovariance ? 'tbl_corr_001' : 'tbl_regimes_001',
        rationale: 'Expose intermediate analytical output for direct inspection.',
        createdAt: '2026-02-28T10:03:00Z',
        content: requestsCovariance
          ? {
              columns: ['symbol', 'AAPL', 'MSFT', 'NVDA'],
              rows: [
                { symbol: 'AAPL', AAPL: 0.00034, MSFT: 0.00021, NVDA: 0.00048 },
                { symbol: 'MSFT', AAPL: 0.00021, MSFT: 0.00029, NVDA: 0.00031 },
                { symbol: 'NVDA', AAPL: 0.00048, MSFT: 0.00031, NVDA: 0.00092 },
              ],
            }
          : {
              columns: ['regime', 'periods', 'avgDrawdownPct'],
              rows: [
                { regime: 'Low Vol', periods: 18, avgDrawdownPct: -2.6 },
                { regime: 'Mid Vol', periods: 11, avgDrawdownPct: -5.1 },
                { regime: 'High Vol', periods: 7, avgDrawdownPct: -9.8 },
              ],
            },
      },
      {
        id: 'blk_chart_001',
        kind: 'chart',
        title: 'Rolling Volatility',
        sourceTool: 'plot',
        dataRef: 'chart_rolling_vol_001',
        rationale: 'Visualize volatility trend to contextualize periods of weak performance.',
        createdAt: '2026-02-28T10:04:00Z',
        content: {
          chartType: 'line',
          xKey: 'label',
          yKey: 'value',
          data: [
            { label: '2025-07', value: 15.4 },
            { label: '2025-08', value: 16.1 },
            { label: '2025-09', value: 16.8 },
            { label: '2025-10', value: 17.6 },
            { label: '2025-11', value: 19.4 },
            { label: '2025-12', value: 21.1 },
            { label: '2026-01', value: 22.7 },
            { label: '2026-02', value: 21.4 },
          ],
        },
      },
      {
        id: 'blk_chart_002',
        kind: 'chart',
        title: 'Correlation Heatmap',
        sourceTool: 'plot',
        dataRef: 'chart_corr_heatmap_001',
        rationale: 'Use a heatmap to quickly compare pairwise return correlations.',
        createdAt: '2026-02-28T10:04:30Z',
        content: {
          chartType: 'heatmap',
          xKey: 'x',
          yKey: 'y',
          data: [
            { x: 'AAPL', y: 'AAPL', value: 1.0 },
            { x: 'AAPL', y: 'MSFT', value: 0.74 },
            { x: 'AAPL', y: 'NVDA', value: 0.68 },
            { x: 'MSFT', y: 'AAPL', value: 0.74 },
            { x: 'MSFT', y: 'MSFT', value: 1.0 },
            { x: 'MSFT', y: 'NVDA', value: 0.63 },
            { x: 'NVDA', y: 'AAPL', value: 0.68 },
            { x: 'NVDA', y: 'MSFT', value: 0.63 },
            { x: 'NVDA', y: 'NVDA', value: 1.0 },
          ],
        },
      },
      {
        id: 'blk_chart_003',
        kind: 'chart',
        title: 'Avg Max Drawdown by Regime (%)',
        sourceTool: 'plot',
        dataRef: 'chart_regime_bar_001',
        rationale: 'Use bars to compare average drawdown across regimes.',
        createdAt: '2026-02-28T10:04:35Z',
        content: {
          chartType: 'bar',
          xKey: 'label',
          yKey: 'value',
          data: [
            { label: 'Low Vol', value: 2.6 },
            { label: 'Mid Vol', value: 5.1 },
            { label: 'High Vol', value: 9.8 },
          ],
        },
      },
      {
        id: 'blk_chart_004',
        kind: 'chart',
        title: 'Return Distribution',
        sourceTool: 'plot',
        dataRef: 'chart_hist_001',
        rationale: 'Histogram reveals return concentration and tail behavior.',
        createdAt: '2026-02-28T10:04:40Z',
        content: {
          chartType: 'histogram',
          xKey: 'label',
          yKey: 'value',
          data: [
            { label: '-6% to -4%', value: 4 },
            { label: '-4% to -2%', value: 11 },
            { label: '-2% to 0%', value: 19 },
            { label: '0% to 2%', value: 24 },
            { label: '2% to 4%', value: 15 },
            { label: '4% to 6%', value: 7 },
          ],
        },
      },
      {
        id: 'blk_chart_005',
        kind: 'chart',
        title: 'Cumulative Return Area',
        sourceTool: 'plot',
        dataRef: 'chart_area_001',
        rationale: 'Area chart highlights cumulative growth trajectory over time.',
        createdAt: '2026-02-28T10:04:45Z',
        content: {
          chartType: 'area',
          xKey: 'label',
          yKey: 'value',
          data: [
            { label: '2025-07', value: 100.0 },
            { label: '2025-08', value: 103.2 },
            { label: '2025-09', value: 107.8 },
            { label: '2025-10', value: 111.5 },
            { label: '2025-11', value: 116.9 },
            { label: '2025-12', value: 121.3 },
            { label: '2026-01', value: 125.6 },
            { label: '2026-02', value: 123.9 },
          ],
        },
      },
      {
        id: 'blk_chart_006',
        kind: 'chart',
        title: 'Risk-Return Scatter',
        sourceTool: 'plot',
        dataRef: 'chart_scatter_001',
        rationale: 'Scatter chart compares expected return vs realized volatility.',
        createdAt: '2026-02-28T10:04:50Z',
        content: {
          chartType: 'scatter',
          xKey: 'x',
          yKey: 'value',
          data: [
            { x: 12.8, value: 5.9 },
            { x: 14.6, value: 7.2 },
            { x: 16.9, value: 8.6 },
            { x: 19.3, value: 10.4 },
            { x: 22.1, value: 12.1 },
            { x: 24.5, value: 13.0 },
          ],
        },
      },
      {
        id: 'blk_chart_007',
        kind: 'chart',
        title: 'Recent Candles',
        sourceTool: 'plot',
        dataRef: 'chart_candle_001',
        rationale: 'Candlestick chart captures intraperiod price structure.',
        createdAt: '2026-02-28T10:04:55Z',
        content: {
          chartType: 'candlestick',
          xKey: 'label',
          data: [
            { label: '2026-02-18', open: 196.4, close: 198.2, low: 195.7, high: 199.1 },
            { label: '2026-02-19', open: 198.0, close: 201.6, low: 197.1, high: 202.4 },
            { label: '2026-02-20', open: 201.5, close: 200.3, low: 199.2, high: 202.8 },
            { label: '2026-02-21', open: 200.1, close: 203.7, low: 199.4, high: 204.5 },
            { label: '2026-02-24', open: 203.4, close: 205.2, low: 202.2, high: 206.3 },
            { label: '2026-02-25', open: 205.0, close: 203.9, low: 203.0, high: 206.1 },
          ],
        },
      },
      {
        id: 'blk_chart_008',
        kind: 'chart',
        title: 'Return Dispersion Boxplot',
        sourceTool: 'plot',
        dataRef: 'chart_box_001',
        rationale: 'Boxplots show median, spread, and tails by regime.',
        createdAt: '2026-02-28T10:05:00Z',
        content: {
          chartType: 'boxplot',
          xKey: 'label',
          data: [
            { label: 'Low Vol', min: -1.1, q1: -0.2, median: 0.3, q3: 0.7, max: 1.5 },
            { label: 'Mid Vol', min: -2.6, q1: -0.8, median: 0.1, q3: 1.0, max: 2.2 },
            { label: 'High Vol', min: -5.4, q1: -1.7, median: -0.3, q3: 1.3, max: 3.8 },
          ],
        },
      },
      {
        id: 'blk_chart_009',
        kind: 'chart',
        title: 'PnL Attribution Waterfall',
        sourceTool: 'plot',
        dataRef: 'chart_waterfall_001',
        rationale: 'Waterfall clarifies positive and negative PnL contributors.',
        createdAt: '2026-02-28T10:05:05Z',
        content: {
          chartType: 'waterfall',
          xKey: 'label',
          yKey: 'value',
          data: [
            { label: 'Signal Alpha', value: 13.2 },
            { label: 'Transaction Costs', value: -2.4 },
            { label: 'Slippage', value: -1.1 },
            { label: 'Borrow + Fees', value: -0.7 },
            { label: 'Risk Overlay', value: 1.4 },
          ],
        },
      },
      {
        id: 'blk_chart_010',
        kind: 'chart',
        title: 'Sector Exposure Treemap',
        sourceTool: 'plot',
        dataRef: 'chart_treemap_001',
        rationale: 'Treemap shows concentration across sector sleeves.',
        createdAt: '2026-02-28T10:05:10Z',
        content: {
          chartType: 'treemap',
          data: [
            { name: 'Technology', value: 38 },
            { name: 'Financials', value: 21 },
            { name: 'Healthcare', value: 17 },
            { name: 'Industrials', value: 13 },
            { name: 'Utilities', value: 11 },
          ],
        },
      },
      {
        id: 'blk_error_001',
        kind: 'error',
        title: 'Retry Log',
        sourceTool: 'run_python',
        rationale: 'Demonstrates self-correction visibility for notebook auditability.',
        createdAt: '2026-02-28T10:05:00Z',
        content: {
          errorType: 'KeyError',
          message: "Column 'returns_1d' missing in first attempt; retry used 'return_1d'.",
          retryCount: 1,
        },
      },
      {
        id: 'blk_text_002',
        kind: 'text',
        title: 'Conclusion',
        sourceTool: 'save_to_report',
        rationale: 'Provide a concise, traceable finding from the generated evidence blocks.',
        createdAt: '2026-02-28T10:06:00Z',
        content: {
          body: requestsCovariance
            ? 'NVDA remains highly correlated with the rest of the basket, suggesting stronger common-factor sensitivity.'
            : 'High-volatility regimes account for most drawdown depth, while low-volatility regimes show materially tighter loss bands.',
        },
      },
    ],
  }
}

const isExplorePrompt = (prompt: string): boolean =>
  /(show|explore|dataset|data|stocks from|price history)/i.test(prompt)

const isBacktestPrompt = (prompt: string): boolean =>
  /(backtest|run strategy|strategy run|test strategy|simulate|trading strategy)/i.test(prompt)

const isAnalysisNotebookPrompt = (prompt: string): boolean =>
  /(covariance|correlation|diagnostics follow|why did this backtest|investigate further|notebook)/i.test(prompt)

export const mockChatAdapter: ChatAdapter = {
  async chat(request: ChatRequest): Promise<ChatResponse> {
    await wait(500)

    if (isAnalysisNotebookPrompt(request.message)) {
      return {
        session_id: request.session_id,
        message:
          'Built an analysis notebook with tool-driven diagnostics, including covariance context, plots, and report-ready findings.',
        data: {
          type: 'analysis_notebook',
          payload: buildMockAnalysisNotebookPayload(request.message),
        },
      }
    }

    if (isBacktestPrompt(request.message)) {
      return {
        session_id: request.session_id,
        message: 'Backtest completed for the requested strategy on the selected universe and date range.',
        data: {
          type: 'backtest',
          payload: buildMockBacktestPayload(),
        },
      }
    }

    if (isExplorePrompt(request.message)) {
      return {
        session_id: request.session_id,
        message: 'Pulled 120 tech stocks over 1,500 trading days with summary metrics.',
        data: {
          type: 'data_exploration',
          payload: buildMockExplorePayload(request.message),
        },
      }
    }

    return {
      session_id: request.session_id,
      message: 'I can help you explore stock data or backtest trading strategies. Try asking to show tech stocks from 2010 to 2015.',
      data: null,
    }
  },
}
