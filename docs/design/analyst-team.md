# Analyst Team Design

**Status: target architecture.**

The Analyst Team transforms a research question into structured evidence. The
Research Planner acts as the team orchestrator: it identifies the required
evidence and delegates only to the relevant domain analysts.

## Agents

| Agent | Responsibility | Main data |
| --- | --- | --- |
| Research Planner | Decomposes the question and coordinates analyst tasks | User prompt |
| Market Analyst | Evaluates historical and current market behavior | Price, volume, returns, volatility, drawdowns, moving averages |
| Sentiment Analyst | Measures investor attention, tone, and disagreement | StockTwits messages, Reddit discussions, derived sentiment |
| News Analyst | Retrieves articles and extracts market-moving events | Company, industry, market, and global news |
| Macro Analyst | Evaluates the economic and policy backdrop | FRED series, releases, rates, yields, and credit spreads |
| Fundamental Analyst | Evaluates company financial condition and operating performance | Company data, statements, ratios, and valuation |

## Team Flow

```text
Research question
    -> Research Planner selects relevant analysts
    -> Analysts return minimal evidence-backed findings
    -> Research Planner validates and bundles the reports
    -> Research Team receives the unchanged reports
```

After delegation, the Research Planner has a deliberately small role:

1. Collect every requested analyst response.
2. Validate the response shape and confirm that each `evidence_id` is backed by
   a real tool result in the job-local Evidence Store.
3. Retry a failed or malformed analyst once.
4. Bundle the valid reports with the original research question.
5. Forward the bundle to the Research Team without rewriting the findings.

The planner does not rank findings, remove contradictory evidence, synthesize
an investment thesis, calculate new metrics, or generate a strategy. Those
responsibilities belong to the Research Team. If an analyst still fails after
one retry, the planner forwards the available reports and records the missing
coverage as a limitation rather than inventing evidence.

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

## Analyst Output

Analysts return findings instead of passing entire conversations to the
Research Team. The competition-oriented contract is intentionally minimal:

```python
AnalystOutput:
    analyst
    findings
    limitations

EvidenceFinding:
    evidence_id
    claim
    supporting_data
```

Example:

```json
{
  "analyst": "macro",
  "findings": [
    {
      "evidence_id": "macro_01",
      "claim": "Long-term Treasury yields declined during the observation period.",
      "supporting_data": {
        "series": "DGS10",
        "change_percentage_points": -0.42
      }
    }
  ],
  "limitations": [
    "The observation period does not cover a complete economic cycle."
  ]
}
```

`supporting_data` remains a small JSON object so each domain can return the
numbers or events relevant to its finding without introducing a large shared
schema. The Research Team cites `evidence_id` values when it creates a thesis or
hypothesis.

The analyst does not emit source, retrieval time, observation dates, or a
numeric confidence score. Source and time metadata are still required for
financial evidence, but the tool/runtime records them automatically in the
job-local Evidence Store under the same `evidence_id`. This keeps provenance out
of the LLM response contract without discarding it. A numeric model-generated
confidence score is omitted because it adds false precision; limitations and
the underlying provenance are more useful to the Research Critic.

## Research Team Handoff

The Research Planner performs deterministic assembly rather than asking another
model to summarize the reports:

```python
ResearchTeamInput:
    research_question
    analyst_reports: list[AnalystOutput]
```

The reports remain grouped by analyst, and conflicting findings remain in the
handoff. An empty `findings` list is valid when its `limitations` explain why no
usable evidence was available.

## Evidence Store

The Evidence Store is a small job-local runtime registry, not another agent
output or a general-purpose database. For each `evidence_id`, it retains the
tool result and provenance needed to verify the finding, including its provider,
request or series identifier, retrieval time, and observation period when
applicable. The Research Team and final report can resolve this metadata when
needed, while their normal prompt context stays compact.
