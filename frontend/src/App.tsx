import { Link, Route, Routes, useLocation } from 'react-router-dom'

import { RuntimeWorkspace } from '@/components/runtime/RuntimeWorkspace'
import { AdminChat } from '@/pages/admin/AdminChat'
import { AdminJobDetail } from '@/pages/admin/AdminJobDetail'
import { AdminJobs } from '@/pages/admin/AdminJobs'
import { ResearchSubmission } from '@/pages/admin/ResearchSubmission'
import { ValidationSubmission } from '@/pages/admin/ValidationSubmission'
import { DemoPage } from '@/features/workflow-demo/DemoPage'

function App() {
  return (
    <>
      <Routes>
        <Route path="/" element={<RuntimeWorkspace />} />
        <Route path="/runs/:id" element={<RuntimeWorkspace />} />
        <Route path="/admin" element={<AdminJobs />} />
        <Route path="/admin/chat" element={<AdminChat />} />
        <Route path="/admin/validation" element={<ValidationSubmission />} />
        <Route path="/admin/research" element={<ResearchSubmission />} />
        <Route path="/admin/:id" element={<AdminJobDetail />} />
        <Route path="/demo" element={<DemoPage />} />
      </Routes>
      <AdminShortcut />
    </>
  )
}

function AdminShortcut() {
  const location = useLocation()
  if (location.pathname.startsWith('/admin')) return null

  return (
    <Link
      to="/admin"
      className="fixed bottom-4 right-4 z-50 rounded-lg border border-primary bg-primary px-3.5 py-2 text-sm font-semibold text-white shadow-sm transition hover:border-primary-hover hover:bg-primary-hover"
    >
      Admin
    </Link>
  )
}

export default App
