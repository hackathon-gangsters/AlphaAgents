# Analyst Team Design

**Status: target architecture.**

The Analyst Team transforms a research question into structured evidence. A
Research Planner identifies the required evidence and delegates only to the
relevant domain analysts.

## Agents

| Agent | Responsibility | Main data |
| --- | --- | --- |
| Research Planner | Decomposes the question and coordinates analyst tasks | User prompt |
| Market Analyst | Evaluates historical and current market behavior | Price, volume, returns, volatility, drawdowns, moving averages |
| Sentiment Analyst | Measures investor attention, tone, and disagreement | StockTwits messages, Reddit discussions, derived sentiment |
| News Analyst | Retrieves articles and extracts market-moving events | Company, industry, market, and global news |
| Macro Analyst | Evaluates the economic and policy backdrop | FRED series, releases, rates, yields, and credit spreads |
| Fundamental Analyst | Evaluates company financial condition and operating performance | Company data, statements, ratios, and valuation |

## Tools and Data

| Analyst | Tool or data | Provider | What to retrieve or calculate |
| --- | --- | --- | --- |
| Market | Price and volume history | Yahoo Finance via `yfinance` | `yf.Ticker(symbol).history(start=start, end=end)` |
|  | Descriptive market metrics | Calculated locally | Returns, realized volatility, drawdown, volume changes, and moving averages |
|  | Current market snapshot | Yahoo Finance via `yfinance` | Recent price, volume, market cap, 52-week range, and related market data |
| Sentiment | Retail investor discussion | StockTwits public API | Recent messages from the symbol stream |
|  | Community discussion | Reddit RSS or API | Ticker, company, and theme mentions in relevant finance communities |
|  | Sentiment metrics | Calculated locally or Gemini | Polarity, mention volume, disagreement, and changes over time |
| News | Company-specific news | Yahoo Finance news | `get_news(ticker, start_date, end_date)` through a vendor wrapper |
|  | Market, industry, and global news | Yahoo Finance news | Keyword and theme searches through the same wrapper |
|  | Event extraction | Gemini over retrieved articles | Event, date, affected entities, expected mechanism, and source |
| Macro | Economic time series | FRED API | CPI, unemployment, Fed Funds, Treasury yields, GDP, and credit spreads |
|  | Macro releases | FRED API | Releases and series relevant to the research question |
|  | Derived macro measures | Calculated locally | Yield curve, inflation change, rate change, spread change, and growth trends |
| Fundamental | Company overview | Yahoo Finance via `yfinance` | `yf.Ticker(ticker).info` |
|  | Income statement | Yahoo Finance via `yfinance` | `.quarterly_income_stmt` and `.income_stmt` |
|  | Balance sheet | Yahoo Finance via `yfinance` | `.quarterly_balance_sheet` and `.balance_sheet` |
|  | Cash flow statement | Yahoo Finance via `yfinance` | `.quarterly_cashflow` and `.cashflow` |
|  | Derived fundamentals | Calculated locally | Revenue growth, margins, leverage, FCF, ROIC-like measures, and valuation ratios |

## Evidence Store

Analysts save individual findings instead of passing entire conversations to
the Research Team. A minimal item is:

```python
EvidenceItem:
    source_agent
    category
    claim
    supporting_data
    source
    timestamp
    confidence
```

Example:

```json
{
  "source_agent": "macro_analyst",
  "category": "macro",
  "claim": "Treasury yields declined during the observation period",
  "supporting_data": {
    "series": "DGS10",
    "change": -0.42
  },
  "source": "FRED",
  "confidence": 0.94
}
```

Every evidence item should distinguish retrieved facts from locally calculated
metrics and model interpretation. Sources and observation dates are mandatory
for claims that can change over time.

