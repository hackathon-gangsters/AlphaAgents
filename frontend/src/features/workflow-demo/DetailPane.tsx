import { DemoArtifactView } from '@/features/workflow-demo/DemoArtifactView'
import type { NodeRunState, WorkflowEvent, WorkflowNode } from '@/features/workflow-demo/types'

function relativeTime(event: WorkflowEvent): string {
  return `${(event.atMs / 1000).toFixed(1)}s`
}

function eventLabel(event: WorkflowEvent): string {
  return event.kind.replaceAll('_', ' ')
}

function duration(state: NodeRunState): string {
  if (state.startedAtMs === undefined) return 'Not started'
  const end = state.completedAtMs ?? state.events.at(-1)?.atMs ?? state.startedAtMs
  return `${Math.max(0, (end - state.startedAtMs) / 1000).toFixed(1)} seconds`
}

export function DetailPane({
  node,
  state,
  prompt,
}: {
  node: WorkflowNode
  state: NodeRunState
  prompt: string
}) {
  const isPrompt = node.id === 'user_idea'
  const hasCompleted = state.status === 'completed'

  return (
    <section className="demo-detail-pane" aria-label="Selected workflow detail">
      <header className="demo-detail-hero">
        <div>
          <p className="demo-eyebrow">{node.team}</p>
          <h1>{node.label}</h1>
          <p>{node.description}</p>
        </div>
        <span className={`demo-status demo-status--${state.status}`}>{state.status}</span>
      </header>

      <section className="demo-detail-section demo-detail-section--summary">
        <h3>Run summary</h3>
        {isPrompt ? (
          <p className="demo-prompt-quote">“{prompt}”</p>
        ) : hasCompleted && node.resultSummary ? (
          <p className="demo-artifact-copy">{node.resultSummary}</p>
        ) : state.status === 'running' ? (
          <p className="demo-artifact-copy">This stage is receiving fixture events now. Its raw activity appears below.</p>
        ) : (
          <p className="demo-artifact-copy">This stage has not produced an output yet.</p>
        )}
        <dl className="demo-run-metadata">
          <div><dt>Kind</dt><dd>{node.kind}</dd></div>
          <div><dt>Duration</dt><dd>{duration(state)}</dd></div>
          <div><dt>Tool calls</dt><dd>{state.tools.length}</dd></div>
        </dl>
      </section>

      {state.warnings.length > 0 && (
        <section className="demo-detail-section demo-warning-section">
          <h3>Warnings</h3>
          <ul>{state.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
        </section>
      )}

      <section className="demo-detail-section">
        <h3>Raw activity</h3>
        {state.events.length === 0 ? (
          <p className="demo-empty-copy">No actor-specific events have arrived for this stage.</p>
        ) : (
          <ol className="demo-activity-list">
            {state.events.map((event, index) => (
              <li key={`${event.atMs}-${index}`}>
                <div className="demo-activity-list__meta">
                  <time>{relativeTime(event)}</time>
                  <span className={`demo-event-kind demo-event-kind--${event.kind}`}>{eventLabel(event)}</span>
                  {event.name ? <strong>{event.name}</strong> : null}
                </div>
                <pre>{event.text}</pre>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section className="demo-detail-section">
        <h3>Tools</h3>
        {state.tools.length === 0 ? (
          <p className="demo-empty-copy">This stage has not called a fixture tool.</p>
        ) : (
          <div className="demo-tool-list">
            {state.tools.map((tool) => (
              <article key={tool.id} className="demo-tool-card">
                <div>
                  <strong>{tool.name}</strong>
                  <span className={`demo-tool-status demo-tool-status--${tool.status}`}>{tool.status}</span>
                </div>
                <pre>{tool.input}</pre>
                {tool.result ? <p>{tool.result}</p> : <p className="demo-empty-copy">Awaiting result…</p>}
              </article>
            ))}
          </div>
        )}
      </section>

      {hasCompleted && node.artifact ? <DemoArtifactView artifact={node.artifact} /> : null}
    </section>
  )
}
