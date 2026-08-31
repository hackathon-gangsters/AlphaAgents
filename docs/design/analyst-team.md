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

```mermaid
sequenceDiagram
    participant U as User
    participant RP as Research Planner
    participant A as Relevant Analyst(s)
    participant T as Analyst Tools
    participant ES as Evidence Store
    participant RT as Research Team

    U->>RP: Research question
    Note over RP,A: Planner selects only relevant analysts; selected analysts may run in parallel
    RP->>A: Focused analyst task
    A->>T: Retrieve data or calculate metric
    T->>ES: Register tool result and provenance
    T-->>A: evidence_id + bounded tool result
    A-->>RP: AnalystOutput
    RP->>RP: Validate every report and evidence_id
    alt Failed or malformed report
        RP->>A: One repair attempt
        A-->>RP: Repaired AnalystOutput
    end
    RP-->>RT: Question + validated, unchanged reports
    ES-->>RT: Decision-relevant data for referenced evidence IDs
```

The Evidence Store is not the cross-team message. It holds runtime provenance
and tool results. `ResearchTeamInput` is the cross-team message, and its
`evidence_id` values link back to that store.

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
coverage as a limitation rather than inventing evidence. A specialist exception
that is recovered this way is a completed empty report—not a failed workflow
node. Its technical exception is retained in the runtime diagnostic trace and
logs for operators, while the research handoff receives only the neutral
coverage limitation.

### Artifact ownership

| Component | Receives | Returns or records |
| --- | --- | --- |
| Research Planner | User research question | Focused tasks for selected analysts |
| Domain analyst | One focused task and its tool results | One `AnalystOutput` |
| Analyst tool/runtime | Constrained retrieval or calculation request | An `evidence_id` and bounded result for the analyst; complete record and provenance in the Evidence Store |
| Research Planner after collection | All requested `AnalystOutput` objects | One validated `ResearchTeamInput` |
| Research Team | `ResearchTeamInput` | Two theses, two strategy families, discovery results, and up to two validation finalists |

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
```

Example:

```json
{
  "analyst": "macro",
  "findings": [
    {
      "evidence_id": "macro_01",
      "claim": "Long-term Treasury yields declined during the observation period."
    }
  ],
  "limitations": [
    "The observation period does not cover a complete economic cycle."
  ]
}
```

`evidence_id` points to the complete canonical tool result in the Evidence
Store. The analyst does not copy that data into its report. When the workflow
constructs the Research Team context, it resolves every referenced ID and
includes those evidence records alongside the reports. The Research Team cites
the same IDs when it creates a thesis or hypothesis.

The analyst does not emit source, retrieval time, observation dates, or a
numeric confidence score in its LLM response. Source and time metadata are still
required for financial evidence, so the tool/runtime records them automatically
under the same `evidence_id`; deterministic handoff assembly copies only
`observation_end_date` into `ResearchEvidence` so the Research workflow can
enforce its cutoff. This keeps operational provenance out of the LLM response
without discarding it. A numeric model-generated confidence score is omitted
because it adds false precision; limitations and underlying provenance are more
useful than a model-generated confidence.

## Research Team Handoff

The Research Planner performs deterministic assembly rather than asking another
model to summarize the reports:

```python
ResearchTeamInput:
    research_question
    analyst_reports: list[AnalystOutput]
    evidence: list[ResearchEvidence]

ResearchEvidence:
    evidence_id
    observation_end_date
    data
```

The reports remain grouped by analyst, and conflicting findings remain in the
handoff. `evidence` contains only the decision-relevant data for every
`evidence_id` cited by those reports. It does not copy runtime provenance into
the normal Research Team context. An empty `findings` list is valid when its
`limitations` explain why no usable evidence was available.

Example bundle:

```json
{
  "research_question": "Does the current environment support a momentum strategy?",
  "analyst_reports": [
    {
      "analyst": "market",
      "findings": [
        {
          "evidence_id": "market_01",
          "claim": "Intermediate-horizon price momentum was positive."
        }
      ],
      "limitations": []
    },
    {
      "analyst": "macro",
      "findings": [
        {
          "evidence_id": "macro_01",
          "claim": "Long-term Treasury yields declined."
        }
      ],
      "limitations": [
        "The period does not cover a complete economic cycle."
      ]
    }
  ],
  "evidence": [
    {
      "evidence_id": "market_01",
      "observation_end_date": "2021-12-31",
      "data": {
        "symbol": "AAPL",
        "lookback_months": 6,
        "starting_price": 184.20,
        "ending_price": 218.09,
        "return_pct": 18.4
      }
    },
    {
      "evidence_id": "macro_01",
      "observation_end_date": "2021-12-31",
      "data": {
        "series": "DGS10",
        "start_value_pct": 4.62,
        "end_value_pct": 4.20,
        "change_percentage_points": -0.42
      }
    }
  ]
}
```

## Evidence Store

The Evidence Store is a small job-local runtime registry, not another agent
output or a general-purpose database. For each `evidence_id`, it retains the
tool result and provenance needed to verify the finding, including its provider,
request or series identifier, retrieval time, and observation period when
applicable. The Thesis Researcher receives only the values and measurement
context needed to evaluate each cited finding. Full provenance remains in the
runtime for audit and deterministic input validation; large raw provider
payloads do not enter any model context.
