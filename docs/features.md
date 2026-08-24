# Main Demo Features

## 1. Data Explorer

**Purpose:** Pull and summarize data

### What it does
- User requests a time range and a group of US stocks
- System pulls daily price data (Open/High/Low/Close, Volume)
- System displays a comprehensive summary

### Example prompt
```
I want to see US tech stocks from 2010 to 2015.
```

### Example output
- **Data pulled:** 120 stocks, 1,500 trading days each (some missing data)
- **Charts generated:**
  - Price trend over time
  - Daily returns distribution
  - Volatility over time
- **Insights:**
  - "2011 was more volatile than 2013"
  - "Top 10 gainers/losers identified"

---

## 2. Strategy Backtest

**Purpose:** Turn a trading rule into results

### What it does
- User describes a trading rule in plain English
- System converts rule into structured "strategy settings"
- System pulls required data
- System runs backtest and returns results

### Example prompt
```
From 2015–2020, buy fintech stocks when they hit a new all-time high.
Sell when price doubles, stop loss at half the buy price.
Use 2% of the portfolio per trade.
```

### Example output

**System assumptions:**
- All-time high = highest close in the last X years
- Buy happens at next day's open price
- Max number of open positions at once = [defined value]

**Results:**
- Total return
- Worst drawdown (biggest drop)
- Win rate
- Number of trades
- Portfolio value chart over time
- List of biggest winning/losing trades

---

## 3. Strategy Planner

**Purpose:** Ask clarifying questions before running backtest

### What it does
- Identifies incomplete strategy descriptions
- Asks short clarifying questions
- Suggests reasonable defaults
- Prevents running backtests on vague instructions

### Example prompt (incomplete)
```
Buy when price is above a moving average.
```

### System questions (examples)
- Which stocks should we trade?
  - Options: S&P 500, tech sector, or specific tickers
- What time range should we test?
  - Options: 2010–2015, 2015–2020, etc.
- Which moving average length?
  - Options: 60 days, 90 days, 120 days
- When do we buy/sell?
  - Options: same day close or next day open
- Do we limit how many positions can be open at once?

### Example output
- After Q&A, system displays final strategy settings
- System proceeds to run the backtest

---

## 4. Strategy Diagnostics

**Purpose:** Explain why a strategy performed the way it did

### What it does
- Analyzes backtest results
- Explains outcomes in plain language
- Identifies key performance drivers

### Example insights
- "Most profits came from a small number of trades in 2019"
- "The strategy loses money during sideways markets"
- "Big drops happen when many trades trigger at once"
- "Results are very sensitive to trading costs (fees/slippage)"

---

## 5. Guided Improvements

**Purpose:** Test small, controlled experiments to improve strategy

### What it does
- Suggests a few reasonable tweaks
- Tests variations in a limited way (not endless optimization)
- Reports which changes help and which don't

### Example improvements tested
- **Moving average length:** 60 vs 90 vs 120 days
- **Stop loss adjustment:** 40% vs 50% vs 60%
- **Profit taking:** 1.5x vs 2.0x
- **Stock groups:** tech vs finance vs healthcare

### Example output
- **Comparison table:** baseline vs 3–6 variations
- **Conclusions:**
  - "90-day average worked best in 2010–2018, but not in 2019–2020"
  - "A slightly tighter stop loss reduced the biggest drawdown"

---

## 6. Reproducible Report

**Purpose:** Enable exact replication of results

### What it does
Every run outputs a complete "recipe" containing:

- **Stocks used:** Which securities were included
- **Date range:** Start and end dates
- **Strategy settings:** All parameter values
- **Assumptions:** 
  - Buy/sell price timing
  - Trading fees
  - Slippage
  - Other execution details

### Example
```
Run ID: 2026-02-14-001
Universe: S&P 500 tech sector
Period: 2010–2015
Frequency: Daily
Execution: Buy at next open
Trading cost: 0.05% per trade
```
