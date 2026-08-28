import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { submitJob } from '@/api/runtimeClient'
import type { ScalarParameter } from '@/api/runtimeTypes'

const DEFAULT_PARAMETERS = JSON.stringify(
  {
    lookback_trading_days: {
      value: 126,
      description: 'Momentum lookback window.',
      unit: 'trading_days',
    },
    entry_percentile: {
      value: 0.8,
      description: 'Minimum cross-sectional momentum percentile for entry.',
    },
  },
  null,
  2,
)

const DEFAULT_STRATEGY_CODE = `def generate_signals(data, parameters):
    lookback = parameters["lookback_trading_days"]
    rank = data["close"].pct_change(lookback).rank(pct=True)
    return rank.ge(parameters["entry_percentile"])
`

function splitLines(value: string): string[] {
  return value
    .split('\n')
    .map((item) => item.trim())
    .filter(Boolean)
}

function splitSymbols(value: string): string[] {
  return value
    .split(',')
    .map((item) => item.trim().toUpperCase())
    .filter(Boolean)
}

function inputClassName(error?: string): string {
  return `w-full rounded border bg-zinc-950 px-3 py-2 text-sm text-zinc-100 outline-none ${
    error ? 'border-rose-500' : 'border-zinc-700 focus:border-indigo-500'
  }`
}

export function ValidationSubmission() {
  const navigate = useNavigate()
  const [hypothesisId, setHypothesisId] = useState('momentum-smoke-v1')
  const [version, setVersion] = useState('1')
  const [thesis, setThesis] = useState(
    'Intermediate-horizon momentum may persist after explicit trading costs.',
  )
  const [rationale, setRationale] = useState(
    'Validate a small liquid-US-equity momentum hypothesis.',
  )
  const [universe, setUniverse] = useState('AAPL, MSFT, NVDA, AMZN, GOOGL')
  const [benchmark, setBenchmark] = useState('SPY')
  const [signalDescription, setSignalDescription] = useState(
    'Rank trailing adjusted-close momentum cross-sectionally.',
  )
  const [entryRule, setEntryRule] = useState(
    'Buy securities meeting the frozen momentum threshold.',
  )
  const [exitRule, setExitRule] = useState(
    'Exit when the signal no longer meets the threshold.',
  )
  const [holdingPeriod, setHoldingPeriod] = useState('Rebalanced daily.')
  const [parameters, setParameters] = useState(DEFAULT_PARAMETERS)
  const [strategyCode, setStrategyCode] = useState(DEFAULT_STRATEGY_CODE)
  const [warmupTradingDays, setWarmupTradingDays] = useState('126')
  const [maxPositions, setMaxPositions] = useState('3')
  const [supportingEvidence, setSupportingEvidence] = useState(
    'smoke-test: manually submitted hypothesis',
  )
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)

    let parsedParameters: Record<string, ScalarParameter>
    try {
      const parsed: unknown = JSON.parse(parameters)
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
        throw new Error('Parameters must be a JSON object.')
      }
      parsedParameters = parsed as Record<string, ScalarParameter>
    } catch (parseError) {
      setError(
        parseError instanceof Error
          ? `Parameters JSON is invalid: ${parseError.message}`
          : 'Parameters JSON is invalid.',
      )
      return
    }

    const symbols = splitSymbols(universe)
    const evidence = splitLines(supportingEvidence)
    const hypothesisVersion = Number(version)
    const warmup = Number(warmupTradingDays)
    const positions = Number(maxPositions)
    if (!hypothesisId.trim() || !thesis.trim() || !rationale.trim()) {
      setError('Hypothesis ID, thesis, and rationale are required.')
      return
    }
    if (symbols.length === 0 || !benchmark.trim()) {
      setError('Provide at least one universe symbol and a benchmark.')
      return
    }
    if (Object.keys(parsedParameters).length === 0 || evidence.length === 0) {
      setError('Provide at least one parameter and one supporting-evidence reference.')
      return
    }
    if (!Number.isInteger(hypothesisVersion) || hypothesisVersion < 1) {
      setError('Version must be a positive whole number.')
      return
    }
    if (!strategyCode.trim()) {
      setError('Strategy source is required.')
      return
    }
    if (!Number.isInteger(warmup) || warmup < 0) {
      setError('Warmup trading days must be a whole number of zero or more.')
      return
    }
    if (!Number.isInteger(positions) || positions < 1 || positions > symbols.length) {
      setError('Max positions must be a whole number between 1 and the universe size.')
      return
    }

    setSubmitting(true)
    try {
      const job = await submitJob({
        session_id: `validation-${crypto.randomUUID()}`,
        message: `Validate frozen hypothesis ${hypothesisId.trim()}.`,
        workflow_kind: 'validation',
        validation_request: {
          hypothesis: {
            hypothesis_id: hypothesisId.trim(),
            hypothesis_version: hypothesisVersion,
            thesis: thesis.trim(),
            rationale: rationale.trim(),
            universe: symbols,
            signal_description: signalDescription.trim(),
            entry_rule: entryRule.trim(),
            exit_rule: exitRule.trim(),
            holding_period: holdingPeriod.trim() || null,
            parameters: parsedParameters,
            strategy_code: strategyCode,
            warmup_trading_days: warmup,
            max_positions: positions,
            benchmark: benchmark.trim().toUpperCase(),
            supporting_evidence: evidence,
          },
        },
      })
      navigate(`/admin/${job.job_id}`)
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'Submission failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="min-h-screen bg-zinc-950 p-6 text-zinc-100">
      <header className="mb-6">
        <Link to="/admin" className="text-sm text-indigo-400 hover:underline">
          ← All jobs
        </Link>
        <h1 className="mt-2 text-2xl font-semibold">New validation run</h1>
        <p className="mt-2 max-w-3xl text-sm text-zinc-400">
          Submit a frozen research hypothesis. Deterministic standard-spec construction
          chooses and freezes explicit test dates before downloading data; investigators
          then review the same immutable experiment evidence.
        </p>
      </header>

      <form onSubmit={submit} className="mx-auto max-w-4xl space-y-6">
        <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5">
          <h2 className="font-medium">Research hypothesis</h2>
          <div className="mt-4 grid gap-4 md:grid-cols-[1fr_120px]">
            <label className="space-y-1 text-sm">
              <span className="text-zinc-300">Hypothesis ID</span>
              <input className={inputClassName()} value={hypothesisId} onChange={(event) => setHypothesisId(event.target.value)} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-zinc-300">Version</span>
              <input className={inputClassName()} type="number" min="1" value={version} onChange={(event) => setVersion(event.target.value)} />
            </label>
          </div>
          <Field label="Thesis" value={thesis} onChange={setThesis} />
          <Field label="Rationale" value={rationale} onChange={setRationale} />
        </section>

        <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5">
          <h2 className="font-medium">Strategy definition</h2>
          <div className="mt-4 grid gap-4 md:grid-cols-[1fr_160px]">
            <label className="space-y-1 text-sm">
              <span className="text-zinc-300">Universe (comma-separated symbols)</span>
              <input className={inputClassName()} value={universe} onChange={(event) => setUniverse(event.target.value)} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-zinc-300">Benchmark</span>
              <input className={inputClassName()} value={benchmark} onChange={(event) => setBenchmark(event.target.value)} />
            </label>
          </div>
          <Field label="Signal description" value={signalDescription} onChange={setSignalDescription} />
          <Field label="Entry rule" value={entryRule} onChange={setEntryRule} />
          <Field label="Exit rule" value={exitRule} onChange={setExitRule} />
          <Field label="Holding period (optional)" value={holdingPeriod} onChange={setHoldingPeriod} />
          <label className="mt-4 block space-y-1 text-sm">
            <span className="text-zinc-300">Strategy source</span>
            <textarea className={`${inputClassName()} min-h-56 font-mono text-xs`} value={strategyCode} onChange={(event) => setStrategyCode(event.target.value)} spellCheck={false} />
          </label>
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <label className="space-y-1 text-sm">
              <span className="text-zinc-300">Warmup trading days</span>
              <input className={inputClassName()} type="number" min="0" step="1" value={warmupTradingDays} onChange={(event) => setWarmupTradingDays(event.target.value)} />
            </label>
            <label className="space-y-1 text-sm">
              <span className="text-zinc-300">Max positions</span>
              <input className={inputClassName()} type="number" min="1" max={Math.max(splitSymbols(universe).length, 1)} step="1" value={maxPositions} onChange={(event) => setMaxPositions(event.target.value)} />
            </label>
          </div>
        </section>

        <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5">
          <h2 className="font-medium">Parameters and evidence</h2>
          <label className="mt-4 block space-y-1 text-sm">
            <span className="text-zinc-300">Parameters (JSON)</span>
            <textarea className={`${inputClassName()} min-h-64 font-mono text-xs`} value={parameters} onChange={(event) => setParameters(event.target.value)} spellCheck={false} />
          </label>
          <label className="mt-4 block space-y-1 text-sm">
            <span className="text-zinc-300">Supporting evidence references (one per line)</span>
            <textarea className={`${inputClassName()} min-h-24`} value={supportingEvidence} onChange={(event) => setSupportingEvidence(event.target.value)} />
          </label>
        </section>

        {error && <p className="rounded border border-rose-900 bg-rose-950/40 p-3 text-sm text-rose-200">{error}</p>}

        <div className="flex justify-end gap-3">
          <Link to="/admin" className="rounded px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-800">Cancel</Link>
          <button type="submit" disabled={submitting} className="rounded bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50">
            {submitting ? 'Submitting…' : 'Start validation'}
          </button>
        </div>
      </form>
    </main>
  )
}

function Field({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <label className="mt-4 block space-y-1 text-sm">
      <span className="text-zinc-300">{label}</span>
      <textarea className={`${inputClassName()} min-h-20`} value={value} onChange={(event) => onChange(event.target.value)} />
    </label>
  )
}
