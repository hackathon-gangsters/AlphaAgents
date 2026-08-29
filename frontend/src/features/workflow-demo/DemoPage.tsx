import { useState } from 'react'
import { Link } from 'react-router-dom'

import { DEMO_PROMPT, nodeById } from '@/features/workflow-demo/demoScenario'
import { DetailPane } from '@/features/workflow-demo/DetailPane'
import { useDemoRun } from '@/features/workflow-demo/useDemoRun'
import { WorkflowPane } from '@/features/workflow-demo/WorkflowPane'
import './workflow-demo.css'

type MobileView = 'workflow' | 'details'

export function DemoPage() {
  const [prompt, setPrompt] = useState(DEMO_PROMPT)
  const [submittedPrompt, setSubmittedPrompt] = useState(DEMO_PROMPT)
  const [mobileView, setMobileView] = useState<MobileView>('workflow')
  const { phase, nodeStates, selectedNodeId, begin, replay, selectNode } = useDemoRun()
  const selectedNode = nodeById.get(selectedNodeId) ?? nodeById.get('research_planner')

  const startDemo = () => {
    const cleanedPrompt = prompt.trim()
    if (!cleanedPrompt) return
    setSubmittedPrompt(cleanedPrompt)
    setMobileView('workflow')
    begin()
  }

  const handleSelectNode = (nodeId: string) => {
    selectNode(nodeId)
    setMobileView('details')
  }

  const handleReplay = () => {
    setMobileView('workflow')
    replay()
  }

  if (phase === 'landing') {
    return (
      <main className="workflow-demo workflow-demo--landing">
        <header className="demo-topbar">
          <Link to="/" className="demo-brand" aria-label="Return to Alpha Agents">Alpha Agents</Link>
          <span className="demo-topbar__label">Competition workflow prototype</span>
        </header>
        <section className="demo-landing-card">
          <p className="demo-eyebrow">Sample scenario · NVDA</p>
          <h1>Run a research campaign</h1>
          <p className="demo-landing-card__intro">
            Watch a complete five-Analyst research workflow resolve into one validation-backed strategy result.
          </p>
          <form onSubmit={(event) => { event.preventDefault(); startDemo() }}>
            <label htmlFor="demo-prompt">Research question</label>
            <textarea
              id="demo-prompt"
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              rows={4}
            />
            <p className="demo-form-hint">This prototype replays fixed NVDA sample evidence over approximately 12 seconds.</p>
            <button type="submit" className="demo-primary-button" disabled={!prompt.trim()}>
              Start workflow
            </button>
          </form>
        </section>
      </main>
    )
  }

  if (!selectedNode) return null

  return (
    <main className="workflow-demo workflow-demo--run">
      <header className="demo-topbar demo-topbar--run">
        <Link to="/" className="demo-brand" aria-label="Return to Alpha Agents">Alpha Agents</Link>
        <div className="demo-run-status" aria-live="polite">
          <span className={`demo-run-status__dot ${phase === 'running' ? 'is-running' : 'is-complete'}`} />
          {phase === 'running' ? 'Running sample scenario' : 'Sample scenario complete'}
        </div>
        {phase === 'completed' ? (
          <button type="button" className="demo-secondary-button" onClick={handleReplay}>Replay demo</button>
        ) : <span className="demo-topbar__label">NVDA fixture</span>}
      </header>

      <section className="demo-prompt-header">
        <p className="demo-eyebrow">Research question</p>
        <p>{submittedPrompt}</p>
      </section>

      <nav className="demo-mobile-switcher" aria-label="Demo views">
        <button type="button" className={mobileView === 'workflow' ? 'is-active' : ''} onClick={() => setMobileView('workflow')}>Workflow</button>
        <button type="button" className={mobileView === 'details' ? 'is-active' : ''} onClick={() => setMobileView('details')}>Details</button>
      </nav>

      <div className="demo-run-layout">
        <div className={`demo-run-pane demo-run-pane--workflow ${mobileView === 'details' ? 'is-mobile-hidden' : ''}`}>
          <WorkflowPane states={nodeStates} selectedNodeId={selectedNode.id} onSelect={handleSelectNode} />
        </div>
        <div className={`demo-run-pane demo-run-pane--details ${mobileView === 'workflow' ? 'is-mobile-hidden' : ''}`}>
          <DetailPane node={selectedNode} state={nodeStates[selectedNode.id]} prompt={submittedPrompt} />
        </div>
      </div>
    </main>
  )
}
