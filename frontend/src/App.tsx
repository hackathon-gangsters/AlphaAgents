import { Link, Route, Routes } from 'react-router-dom'

import { AppShell } from '@/app/AppShell'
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
        <Route path="/" element={<AppShell />} />
        <Route path="/admin" element={<AdminJobs />} />
        <Route path="/admin/chat" element={<AdminChat />} />
        <Route path="/admin/validation" element={<ValidationSubmission />} />
        <Route path="/admin/research" element={<ResearchSubmission />} />
        <Route path="/admin/:id" element={<AdminJobDetail />} />
        <Route path="/demo" element={<DemoPage />} />
      </Routes>
      <Link
        to="/admin"
        className="fixed bottom-3 right-3 z-50 rounded bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white shadow-lg hover:bg-indigo-500"
      >
        Admin
      </Link>
    </>
  )
}

export default App
