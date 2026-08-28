import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { Link } from 'react-router-dom'

import { getJob, streamJobTrace, submitJob } from '@/api/runtimeClient'
import type { JobResultEnvelope, Message, TraceEvent } from '@/api/runtimeTypes'

interface ChatTurn {
  id: string
  role: 'user' | 'assistant'
  content: string
  jobId?: string
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function liveLabel(event: TraceEvent): string {
  if (event.kind === 'subagent_start') return `▶ ${event.name ?? 'subagent'}`
  if (event.kind === 'subagent_end') return `✓ subagent`
  if (event.kind === 'tool_call') return `→ ${event.name ?? 'tool'}`
  if (event.kind === 'tool_result') return `✓ ${event.name ?? 'tool'}`
  if (event.kind === 'workflow_stage') return `● ${event.name ?? 'workflow stage'}`
  if (event.kind === 'thought') return 'thinking…'
  return 'answering…'
}

function resultText(result: JobResultEnvelope | null): string {
  if (result === null) return '(no answer produced)'
  if (result.kind === 'analyst_text') return result.payload.text
  if (result.kind === 'validation_run') {
    return `Validation run completed: ${result.payload.verdict.outcome}. Open the full trace and report.`
  }
  return `Research campaign completed: ${result.payload.outcome}. Open the full trace and report.`
}

export function AdminChat() {
  const [sessionId] = useState(() => crypto.randomUUID())
  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [input, setInput] = useState('')
  const [running, setRunning] = useState(false)
  const [live, setLive] = useState<TraceEvent[]>([])
  const mounted = useRef(true)
  const bottomRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [turns.length, live.length])

  async function send() {
    const message = input.trim()
    if (!message || running) return

    const history: Message[] = turns.map((t) => ({ role: t.role, content: t.content }))
    setTurns((prev) => [...prev, { id: crypto.randomUUID(), role: 'user', content: message }])
    setInput('')
    setRunning(true)
    setLive([])

    let stopStream = () => {}
    try {
      const job = await submitJob({ message, session_id: sessionId, history })
      stopStream = streamJobTrace(job.job_id, (event) => {
        if (event.kind !== 'done' && mounted.current) {
          setLive((prev) => [...prev, event])
        }
      })

      let done = false
      while (!done) {
        await sleep(1500)
        if (!mounted.current) return
        const latest = await getJob(job.job_id)
        if (latest.status === 'succeeded' || latest.status === 'failed') {
          done = true
          const content =
            latest.status === 'succeeded'
              ? resultText(latest.result)
              : `⚠️ ${latest.error ?? 'run failed'}`
          setTurns((prev) => [
            ...prev,
            { id: crypto.randomUUID(), role: 'assistant', content, jobId: job.job_id },
          ])
        }
      }
    } catch (err) {
      setTurns((prev) => [
        ...prev,
        { id: crypto.randomUUID(), role: 'assistant', content: `⚠️ ${(err as Error).message}` },
      ])
    } finally {
      stopStream()
      if (mounted.current) {
        setRunning(false)
        setLive([])
      }
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void send()
    }
  }

  return (
    <main className="flex h-screen flex-col bg-zinc-950 text-zinc-100">
      <header className="flex items-center justify-between border-b border-zinc-800 px-6 py-3">
        <div>
          <Link to="/admin" className="text-sm text-indigo-400 hover:underline">
            ← All jobs
          </Link>
          <h1 className="mt-1 text-lg font-semibold">Test chat</h1>
        </div>
        <span className="font-mono text-xs text-zinc-500">session {sessionId.slice(0, 8)}</span>
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto px-6 py-4">
        {turns.length === 0 && !running && (
          <p className="text-zinc-500">
            Send a message to trigger an agent run (e.g. “buy/hold/sell view on NVDA”).
          </p>
        )}

        {turns.map((turn) => (
          <div
            key={turn.id}
            className={turn.role === 'user' ? 'flex justify-end' : 'flex justify-start'}
          >
            <div
              className={`max-w-[80%] whitespace-pre-wrap rounded-lg px-3 py-2 text-sm ${
                turn.role === 'user'
                  ? 'bg-indigo-600 text-white'
                  : 'bg-zinc-800 text-zinc-100'
              }`}
            >
              {turn.content}
              {turn.jobId && (
                <div className="mt-1">
                  <Link
                    to={`/admin/${turn.jobId}`}
                    className="text-xs text-indigo-300 hover:underline"
                  >
                    view full trace →
                  </Link>
                </div>
              )}
            </div>
          </div>
        ))}

        {running && (
          <div className="flex justify-start">
            <div className="max-w-[80%] rounded-lg bg-zinc-900 px-3 py-2 text-sm text-zinc-400">
              <div className="mb-1 animate-pulse">agent running…</div>
              {live.slice(-6).map((event, i) => (
                <div key={`${event.ts}-${i}`} className="font-mono text-xs text-zinc-500">
                  {liveLabel(event)}
                  {event.text ? ` ${event.text.slice(0, 80)}` : ''}
                </div>
              ))}
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="border-t border-zinc-800 px-6 py-3">
        <div className="flex gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            rows={2}
            placeholder="Message the agent team…  (Enter to send, Shift+Enter for newline)"
            className="flex-1 resize-none rounded border border-zinc-700 bg-zinc-900 px-3 py-2 text-sm text-zinc-100 outline-none focus:border-indigo-500"
            disabled={running}
          />
          <button
            type="button"
            onClick={() => void send()}
            disabled={running || input.trim().length === 0}
            className="self-end rounded bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-40"
          >
            Send
          </button>
        </div>
      </div>
    </main>
  )
}
