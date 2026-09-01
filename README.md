# Alpha Agents

Alpha Agents is a multi-agent quantitative research platform built to discover and validate investment strategies.

It brings together specialized AI analysts, thesis researchers, strategy developers, and validation experts to operate like an autonomous quant research team. Starting with a market idea, Alpha Agents uncovers supporting evidence, transforms the idea into systematic strategies, and pressure-tests them across performance, risk, and changing market conditions.

## Overview

The app turns an equity idea into a research artifact: **explore** data,
**plan** a strategy, **backtest** it deterministically, and **analyze** the
result.

#### Current Architecture

![Alpha Agents architecture](assets/architecture.png)

## Agents

#### Analyst Team

An orchestrator interprets the user's question, dispatches only the relevant
specialist subagents below in parallel, and consolidates their findings into an
analysis report—the evidence the Research Team draws on to construct its
hypotheses:

| Agent       | Function                                                     |
| ----------- | ------------------------------------------------------------ |
| News        | Searches asset-specific and global news for relevant events  |
| Sentiment   | Gathers social and retail chatter and scores sentiment       |
| Fundamental | Gets financial statements and computes valuation metrics     |
| Market      | Computes price, volume, volatility, and drawdown metrics     |
| Macro       | Gets economic series and releases and derives macro measures |

#### Research Team

Two agents turn analyst evidence into candidate strategies, then bounded
discovery selects finalists:

| Agent               | Function                                                         |
| ------------------- | ---------------------------------------------------------------- |
| Thesis Researcher   | Turns cited evidence into evidence-bound candidate theses        |
| Strategy Researcher | Translates completed theses into executable strategy-family code |

#### Validation Team

Runs a deterministic experiment on a frozen hypothesis, then three
investigators and a verdict step review it on an untouched period, independent
of the Research Team:

| Agent                    | Function                                                                                                              |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------- |
| Performance Investigator | Reviews realized returns, attribution, and rolling performance                                                        |
| Risk Investigator        | Reviews drawdown episodes, tail risk, and worst-period behavior                                                       |
| Robustness Investigator  | Compares parameter variants, subperiods, execution assumptions, and liquidity costs                                   |
| Verdict                  | Synthesizes the investigator reports into a `SUPPORTED`, `MIXED`, `NOT_SUPPORTED`, or `INSUFFICIENT_EVIDENCE` outcome |

## Quick Start for Judges

You need:

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) with Docker
  Compose
- Git and Make (already available on most macOS and Linux development machines)
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/app/apikey)

No local Python, Node.js, database, or data download is required for this path.

```bash
git clone https://github.com/tintinanhquan/AlphaAgents.git
cd AlphaAgents
cp .env.example .env
```

Open `.env` and replace this one value:

```dotenv
GEMINI_API_KEY=your-gemini-api-key
```

Then start everything:

```bash
make stack
```

The first build can take a few minutes. When it finishes, open
**http://localhost:3000** and enter a research question.

Stop the app with:

```bash
make stack-down
```

If startup fails, confirm Docker Desktop is running, ports `3000`, `8100`, and
`8288` are free, and `GEMINI_API_KEY` is set in `.env`. Runtime logs are
available with `make stack-logs`.

## Configuration

[`.env.example`](.env.example) is the single configuration template. The only
required value for the standard setup is `GEMINI_API_KEY`. `FRED_API_KEY` is
optional and enables live economic-data calls by the Macro Analyst.

## Contributors

- Nguyen Duy Anh Quan
- Pham Quoc Trung
- Nguyen Thanh Thao
- Hoang Khoi Nguyen
- Nguyen Hoang Trung Dung
- Nguyen Tiet Nguyen Khoi
