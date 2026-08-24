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
    <main className="grid h-screen grid-cols-[240px_1fr_420px] overflow-hidden bg-zinc-950 text-zinc-100">
      <LeftSidebar />
      <CenterWorkspace />
      <RightPanel />
    </main>
  )
}
