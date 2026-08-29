import { CenterWorkspace } from '@/components/layout/CenterWorkspace'
import { InitialHomepage } from '@/components/layout/InitialHomepage'
import { LeftSidebar } from '@/components/layout/LeftSidebar'
import { RightPanel } from '@/components/layout/RightPanel'
import { useUiStore } from '@/store/uiStore'

export function AppShell() {
  const hasStartedSession = useUiStore((state) => state.hasStartedSession)

  if (!hasStartedSession) {
    return <InitialHomepage />
  }

  return (
    <main className="grid h-screen grid-cols-[240px_minmax(0,1fr)_380px] overflow-hidden bg-canvas text-content xl:grid-cols-[260px_minmax(0,1fr)_420px]">
      <LeftSidebar />
      <CenterWorkspace />
      <RightPanel />
    </main>
  )
}
