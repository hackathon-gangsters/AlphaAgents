import { AnalysisNotebookView } from '@/components/artifacts/AnalysisNotebookView'
import { AnalysisProgressView } from '@/components/artifacts/AnalysisProgressView'
import { BacktestView } from '@/components/artifacts/BacktestView'
import { ComparisonView } from '@/components/artifacts/ComparisonView'
import { DataExplorationView } from '@/components/artifacts/DataExplorationView'
import { DiagnosticsView } from '@/components/artifacts/DiagnosticsView'
import { StreamingProgressView } from '@/components/artifacts/StreamingProgressView'
import { StrategyPlanView } from '@/components/artifacts/StrategyPlanView'
import { selectActiveArtifact, useUiStore } from '@/store/uiStore'
import type {
  AnalysisNotebookPayload,
  BacktestPayload,
  ComparisonPayload,
  DataExplorationPayload,
  DiagnosticsPayload,
  ProcessPayload,
  StrategyPlanPayload,
} from '@/types/artifact'

export function CenterWorkspace() {
  const activeArtifact = useUiStore(selectActiveArtifact)
  const pendingRunId = useUiStore((state) => state.pendingRunId)
  const runProgress = useUiStore((state) => state.runProgress)
  const activeProcessPayload =
    activeArtifact?.type === 'process' ? activeArtifact.payload as ProcessPayload : null
  const showProcessProgress = activeArtifact?.type === 'process'
  const showAnalysisProgress = activeProcessPayload?.intent === 'post_backtest_analysis'

  if (showProcessProgress && showAnalysisProgress) {
    return (
      <section className="h-full min-h-0 overflow-y-auto bg-gradient-to-br from-zinc-950 via-zinc-900 to-emerald-950/25 p-6">
        <AnalysisProgressView
          analysisStages={activeProcessPayload.analysisStages}
          status={activeProcessPayload.status}
          error={activeProcessPayload.error}
        />
      </section>
    )
  }

  if (showProcessProgress) {
    return (
      <section className="h-full min-h-0 overflow-y-auto bg-gradient-to-br from-zinc-950 via-zinc-900 to-emerald-950/25 p-6">
        <StreamingProgressView
          streamingText={activeProcessPayload?.streamingText}
          streamingTimeline={activeProcessPayload?.streamingTimeline}
          streamingToolStatus={activeProcessPayload?.streamingToolStatus}
          status={activeProcessPayload?.status}
          error={activeProcessPayload?.error}
        />
      </section>
    )
  }

  if (!activeArtifact) {
    return (
      <section className="flex h-full min-h-0 flex-col items-center justify-center bg-gradient-to-br from-zinc-950 via-zinc-900 to-emerald-950/25 p-6">
        <div className="text-center">
          <h3 className="text-lg font-medium text-zinc-400">Alpha Agents</h3>
          <p className="mt-2 text-sm text-zinc-500">
            Explore data, plan strategies, or run backtests to see results here.
          </p>
        </div>
      </section>
    )
  }

  return (
    <section className="h-full min-h-0 overflow-y-auto bg-gradient-to-br from-zinc-950 via-zinc-900 to-emerald-950/25 p-6">
      <header className="mb-5 space-y-2">
        <h3 className="text-sm font-semibold uppercase tracking-[0.12em] text-[#ffd0bd]">{activeArtifact.title}</h3>
        {activeArtifact.inputsSummary ? (
          <p className="text-sm text-zinc-300">{activeArtifact.inputsSummary}</p>
        ) : null}
        {pendingRunId ? (
          <p className="inline-flex items-center rounded-full border border-emerald-500/30 bg-emerald-500/15 px-3 py-1 text-xs font-medium text-emerald-200">
            <span className="mr-2 inline-block size-2 animate-pulse rounded-full bg-emerald-500" />
            {runProgress ?? 'Running backtest...'}
          </p>
        ) : null}
      </header>

      {activeArtifact.type === 'data_exploration' ? (
        <DataExplorationView payload={activeArtifact.payload as DataExplorationPayload} />
      ) : null}
      {activeArtifact.type === 'strategy_plan' ? (
        <StrategyPlanView
          artifactId={activeArtifact.id}
          payload={activeArtifact.payload as StrategyPlanPayload}
        />
      ) : null}
      {activeArtifact.type === 'backtest' ? (
        <BacktestView payload={activeArtifact.payload as BacktestPayload} />
      ) : null}
      {activeArtifact.type === 'diagnostics' ? (
        <DiagnosticsView payload={activeArtifact.payload as DiagnosticsPayload} />
      ) : null}
      {activeArtifact.type === 'comparison' ? (
        <ComparisonView payload={activeArtifact.payload as ComparisonPayload} />
      ) : null}
      {activeArtifact.type === 'analysis_notebook' ? (
        <AnalysisNotebookView payload={activeArtifact.payload as AnalysisNotebookPayload} />
      ) : null}
      {activeArtifact.type === 'post_backtest_analysis' ? (
        <AnalysisNotebookView payload={activeArtifact.payload as AnalysisNotebookPayload} />
      ) : null}
    </section>
  )
}
