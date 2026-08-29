import { Button, Card } from '@/components/ui'
import { ResearchHeader } from './ResearchHeader'

interface RuntimeStateScreenProps {
  state: 'loading' | 'unavailable'
  message?: string
  onHome: () => void
  onNewRun: () => void
}

export function RuntimeStateScreen({ state, message, onHome, onNewRun }: RuntimeStateScreenProps) {
  return (
    <main className="flex h-screen flex-col bg-canvas text-content">
      <ResearchHeader onHome={onHome} onNewRun={onNewRun} />
      <div className="flex flex-1 items-center justify-center px-6">
        {state === 'loading' ? (
          <div className="flex items-center gap-2 text-sm text-content-muted">
            <span className="size-3 animate-spin rounded-full border-2 border-border-emphasis border-t-primary" />
            Loading run…
          </div>
        ) : (
          <Card className="max-w-md p-6 text-center">
            <h1 className="text-lg font-semibold text-content">Run unavailable</h1>
            <p className="mt-2 text-sm text-content-muted">
              {message ?? 'This run may have expired or could not be loaded.'}
            </p>
            <Button className="mt-5" onClick={onNewRun}>Start a new run</Button>
          </Card>
        )}
      </div>
    </main>
  )
}
