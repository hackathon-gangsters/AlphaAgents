import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { submitJob } from '@/api/runtimeClient'
import type { AnalystOutput, ResearchEvidence, ResearchTeamInput } from '@/api/runtimeTypes'

function localDate(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

function researchCutoff(asOfDate: string): string | null {
  const match = /^(\d{4})-\d{2}-\d{2}$/.exec(asOfDate)
  if (!match) return null
  return `${Number(match[1]) - 5}-12-31`
}

function discoveryWindow(cutoff: string): string {
  const endYear = Number(cutoff.slice(0, 4))
  return `${endYear - 7}-01-01 to ${cutoff}`
}

const DEFAULT_AS_OF_DATE = localDate()
const DEFAULT_CUTOFF = researchCutoff(DEFAULT_AS_OF_DATE) ?? '2021-12-31'
const DEFAULT_DISCOVERY_WINDOW = discoveryWindow(DEFAULT_CUTOFF)

const DEFAULT_REPORTS = JSON.stringify(
  [
    {
      analyst: 'market',
      findings: [
        {
          evidence_id: 'momentum-baseline-study',
          claim: 'A baseline 126-day price-momentum signal excluding the latest 21 trading days produced positive net performance in the supplied discovery study.',
        },
        {
          evidence_id: 'momentum-trend-confirmation-study',
          claim: 'Adding a 200-day trend confirmation to the momentum signal improved stability across the supplied discovery subperiods.',
        },
      ],
      limitations: [
        'The observations are historical workflow-demo evidence, not forecasts.',
        'The summarized values require source verification before use in investment research.',
      ],
    },
    {
      analyst: 'risk',
      findings: [
        {
          evidence_id: 'momentum-reversal-risk',
          claim: 'The baseline momentum signal experienced its weakest results during sharp market reversals in the supplied discovery study.',
        },
      ],
      limitations: ['The small number of reversal regimes limits inference about future stress periods.'],
    },
  ],
  null,
  2,
)

const DEFAULT_EVIDENCE = JSON.stringify(
  [
    {
      evidence_id: 'momentum-baseline-study',
      observation_end_date: DEFAULT_CUTOFF,
      data: {
        evidence_role: 'supporting',
        study_window: DEFAULT_DISCOVERY_WINDOW,
        universe: ['SPY', 'QQQ', 'IWM', 'EFA'],
        benchmark: 'SPY',
        signal: '126-trading-day return excluding the latest 21 trading days',
        execution: 'Long when the signal is positive; otherwise remain flat.',
        baseline_round_trip_cost_bps: 10,
        completed_trades: 84,
        net_return_pct: 8.2,
        cost_stress_return_pct: 5.9,
        positive_two_year_subperiods: 3,
        total_two_year_subperiods: 4,
      },
    },
    {
      evidence_id: 'momentum-trend-confirmation-study',
      observation_end_date: DEFAULT_CUTOFF,
      data: {
        evidence_role: 'supporting',
        study_window: DEFAULT_DISCOVERY_WINDOW,
        universe: ['SPY', 'QQQ', 'IWM', 'EFA'],
        benchmark: 'SPY',
        signal: 'The baseline momentum signal, active only when close is above its 200-day moving average.',
        execution: 'Long when momentum and trend confirmation are both positive; otherwise remain flat.',
        baseline_round_trip_cost_bps: 10,
        completed_trades: 61,
        net_return_pct: 7.6,
        cost_stress_return_pct: 6.1,
        positive_two_year_subperiods: 4,
        total_two_year_subperiods: 4,
        max_drawdown_pct: -12.4,
        baseline_max_drawdown_pct: -19.8,
      },
    },
    {
      evidence_id: 'momentum-reversal-risk',
      observation_end_date: DEFAULT_CUTOFF,
      data: {
        evidence_role: 'conflicting',
        study_window: DEFAULT_DISCOVERY_WINDOW,
        affected_signal: 'Baseline 126-day momentum excluding the latest 21 trading days',
        observed_regime: 'Sharp market reversals following sustained declines',
        weakest_two_year_subperiod_sharpe: -0.18,
        max_drawdown_pct: -19.8,
        interpretation: 'Historical momentum performance was regime-dependent.',
      },
    },
  ],
  null,
  2,
)

function inputClassName(error = false): string {
  return `w-full rounded border bg-zinc-950 px-3 py-2 text-sm text-zinc-100 outline-none ${
    error ? 'border-rose-500' : 'border-zinc-700 focus:border-indigo-500'
  }`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const date = new Date(`${value}T00:00:00.000Z`)
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value
}

function requiredString(value: unknown, label: string): string {
  if (typeof value !== 'string' || !value.trim()) throw new Error(`${label} is required.`)
  return value.trim()
}

function stringList(value: unknown, label: string): string[] {
  if (!Array.isArray(value)) throw new Error(`${label} must be an array of strings.`)
  return value.map((item, index) => requiredString(item, `${label}[${index}]`))
}

function parseReports(value: string): AnalystOutput[] {
  let parsed: unknown
  try {
    parsed = JSON.parse(value)
  } catch (error) {
    throw new Error(`Analyst reports JSON is invalid: ${error instanceof Error ? error.message : 'Invalid JSON.'}`)
  }
  if (!Array.isArray(parsed)) throw new Error('Analyst reports must be a JSON array.')

  return parsed.map((report, reportIndex) => {
    if (!isRecord(report)) throw new Error(`Analyst report ${reportIndex + 1} must be an object.`)
    const findings = report.findings
    if (!Array.isArray(findings)) throw new Error(`Analyst report ${reportIndex + 1} findings must be an array.`)
    return {
      analyst: requiredString(report.analyst, `Analyst report ${reportIndex + 1} analyst`),
      findings: findings.map((finding, findingIndex) => {
        if (!isRecord(finding)) throw new Error(`Finding ${findingIndex + 1} must be an object.`)
        return {
          evidence_id: requiredString(finding.evidence_id, `Finding ${findingIndex + 1} evidence_id`),
          claim: requiredString(finding.claim, `Finding ${findingIndex + 1} claim`),
        }
      }),
      limitations: stringList(report.limitations, `Analyst report ${reportIndex + 1} limitations`),
    }
  })
}

function parseEvidence(value: string, cutoff: string): ResearchEvidence[] {
  let parsed: unknown
  try {
    parsed = JSON.parse(value)
  } catch (error) {
    throw new Error(`Evidence JSON is invalid: ${error instanceof Error ? error.message : 'Invalid JSON.'}`)
  }
  if (!Array.isArray(parsed)) throw new Error('Evidence must be a JSON array.')

  return parsed.map((evidence, index) => {
    if (!isRecord(evidence)) throw new Error(`Evidence record ${index + 1} must be an object.`)
    const evidenceId = requiredString(evidence.evidence_id, `Evidence record ${index + 1} evidence_id`)
    const observationEndDate = requiredString(evidence.observation_end_date, `Evidence record ${index + 1} observation_end_date`)
    if (!isIsoDate(observationEndDate)) throw new Error(`Evidence ${evidenceId} has an invalid observation_end_date.`)
    if (observationEndDate > cutoff) throw new Error(`Evidence ${evidenceId} is later than the research cutoff ${cutoff}.`)
    if (!isRecord(evidence.data)) throw new Error(`Evidence ${evidenceId} data must be a JSON object.`)
    return {
      evidence_id: evidenceId,
      observation_end_date: observationEndDate,
      data: evidence.data,
    }
  })
}

function validateReferences(reports: AnalystOutput[], evidence: ResearchEvidence[]) {
  const evidenceIds = evidence.map((item) => item.evidence_id)
  if (new Set(evidenceIds).size !== evidenceIds.length) throw new Error('Evidence IDs must be unique.')

  const referencedIds = reports.flatMap((report) => report.findings.map((finding) => finding.evidence_id))
  const knownIds = new Set(evidenceIds)
  const missing = [...new Set(referencedIds.filter((id) => !knownIds.has(id)))]
  if (missing.length > 0) throw new Error(`Findings reference unknown evidence IDs: ${missing.join(', ')}.`)

  const referenced = new Set(referencedIds)
  const unreferenced = evidenceIds.filter((id) => !referenced.has(id))
  if (unreferenced.length > 0) throw new Error(`Every evidence record must be cited by a finding: ${unreferenced.join(', ')}.`)
}

export function ResearchSubmission() {
  const navigate = useNavigate()
  const [researchQuestion, setResearchQuestion] = useState('Do baseline and trend-confirmed intermediate-horizon momentum remain independently testable?')
  const [asOfDate, setAsOfDate] = useState(DEFAULT_AS_OF_DATE)
  const [benchmark, setBenchmark] = useState('SPY')
  const [reports, setReports] = useState(DEFAULT_REPORTS)
  const [evidence, setEvidence] = useState(DEFAULT_EVIDENCE)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const cutoff = researchCutoff(asOfDate)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)

    const today = localDate()
    if (!researchQuestion.trim()) {
      setError('Research question is required.')
      return
    }
    if (!isIsoDate(asOfDate)) {
      setError('Provide a valid as-of date.')
      return
    }
    if (asOfDate > today) {
      setError('The as-of date cannot be in the future.')
      return
    }
    if (!cutoff) {
      setError('The as-of date could not be used to derive a research cutoff.')
      return
    }
    if (!benchmark.trim()) {
      setError('Provide a benchmark symbol.')
      return
    }

    let researchInput: ResearchTeamInput
    try {
      const analystReports = parseReports(reports)
      const researchEvidence = parseEvidence(evidence, cutoff)
      validateReferences(analystReports, researchEvidence)
      researchInput = {
        research_question: researchQuestion.trim(),
        analyst_reports: analystReports,
        evidence: researchEvidence,
      }
    } catch (validationError) {
      setError(validationError instanceof Error ? validationError.message : 'Research input is invalid.')
      return
    }

    setSubmitting(true)
    try {
      const job = await submitJob({
        session_id: `research-${crypto.randomUUID()}`,
        message: `Research campaign: ${researchQuestion.trim()}`,
        workflow_kind: 'research',
        research_request: {
          research_input: researchInput,
          as_of_date: asOfDate,
          benchmark: benchmark.trim().toUpperCase(),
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
        <Link to="/admin" className="text-sm text-indigo-400 hover:underline">← All jobs</Link>
        <h1 className="mt-2 text-2xl font-semibold">New Research campaign</h1>
        <p className="mt-2 max-w-3xl text-sm text-zinc-400">
          Submit dated, evidence-backed analyst input. The runtime keeps the defensible theses and executable strategy families it finds, runs discovery, and independently validates up to two fixed baselines.
        </p>
        <p className="mt-2 max-w-3xl text-sm text-amber-300/90">
          A campaign can progress with one defensible thesis; it never manufactures extra ideas simply to fill a quota. The populated example includes two supporting observations and one risk observation.
        </p>
      </header>

      <form onSubmit={submit} className="mx-auto max-w-4xl space-y-6">
        <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5">
          <h2 className="font-medium">Campaign input</h2>
          <label className="mt-4 block space-y-1 text-sm">
            <span className="text-zinc-300">Research question</span>
            <textarea className={`${inputClassName(Boolean(error && !researchQuestion.trim()))} min-h-24`} value={researchQuestion} onChange={(event) => setResearchQuestion(event.target.value)} />
          </label>
          <div className="mt-4 grid gap-4 md:grid-cols-3">
            <label className="space-y-1 text-sm">
              <span className="text-zinc-300">As-of date</span>
              <input className={inputClassName(Boolean(error && !isIsoDate(asOfDate)))} type="date" max={localDate()} value={asOfDate} onChange={(event) => setAsOfDate(event.target.value)} />
            </label>
            <div className="rounded border border-zinc-800 bg-zinc-950/60 px-3 py-2 text-sm">
              <p className="text-zinc-500">Runtime-derived research cutoff</p>
              <p className="mt-1 font-mono text-zinc-200">{cutoff ?? 'Enter a valid as-of date'}</p>
            </div>
            <label className="space-y-1 text-sm">
              <span className="text-zinc-300">Benchmark</span>
              <input
                className={inputClassName(Boolean(error && !benchmark.trim()))}
                value={benchmark}
                onChange={(event) => setBenchmark(event.target.value)}
                placeholder="SPY"
              />
            </label>
          </div>
        </section>

        <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5">
          <h2 className="font-medium">Typed analyst reports</h2>
          <p className="mt-2 text-sm text-zinc-400">A JSON array of analyst reports. Each finding must cite one supplied evidence ID, and the complete bundle should support two distinct thesis directions.</p>
          <textarea className={`${inputClassName()} mt-4 min-h-72 font-mono text-xs`} value={reports} onChange={(event) => setReports(event.target.value)} spellCheck={false} />
        </section>

        <section className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-5">
          <h2 className="font-medium">Dated evidence</h2>
          <p className="mt-2 text-sm text-zinc-400">A JSON array of decision-relevant data. Include methodology, activity, cost, stability, and relevant counterevidence; observation dates must not exceed the cutoff above.</p>
          <textarea className={`${inputClassName()} mt-4 min-h-72 font-mono text-xs`} value={evidence} onChange={(event) => setEvidence(event.target.value)} spellCheck={false} />
        </section>

        {error && <p className="rounded border border-rose-900 bg-rose-950/40 p-3 text-sm text-rose-200">{error}</p>}

        <div className="flex justify-end gap-3">
          <Link to="/admin" className="rounded px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-800">Cancel</Link>
          <button type="submit" disabled={submitting} className="rounded bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50">
            {submitting ? 'Submitting…' : 'Start Research campaign'}
          </button>
        </div>
      </form>
    </main>
  )
}
