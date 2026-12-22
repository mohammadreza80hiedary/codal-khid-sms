import { FileText } from 'lucide-react'
import { useEffect, useState, type ComponentType } from 'react'

import { Layout, Link } from './components/Layout'
import { SummaryProvider } from './components/summary'
import { ToastProvider } from './components/toast'
import { Card, EmptyState } from './components/ui'
import { LOGOUT_EVENT, token } from './lib/api'
import { useLocation } from './lib/router'
import { Announcements } from './pages/Announcements'
import { Audiences } from './pages/Audiences'
import { Dashboard } from './pages/Dashboard'
import { History } from './pages/History'
import { Login } from './pages/Login'
import { Queue } from './pages/Queue'
import { Settings } from './pages/Settings'
import { Symbols } from './pages/Symbols'

const ROUTES: Record<string, ComponentType> = {
  '/': Dashboard,
  '/queue': Queue,
  '/announcements': Announcements,
  '/symbols': Symbols,
  '/audiences': Audiences,
  '/history': History,
  '/settings': Settings,
}

function NotFound() {
  return (
    <Card>
      <EmptyState icon={FileText} title="این صفحه وجود ندارد">
        <Link to="/" className="font-medium text-brand-700 underline underline-offset-4">
          بازگشت به داشبورد
        </Link>
      </EmptyState>
    </Card>
  )
}

export function App() {
  const [signedIn, setSignedIn] = useState(() => token.get() !== null)
  const { path } = useLocation()

  useEffect(() => {
    const signOut = () => setSignedIn(false)
    window.addEventListener(LOGOUT_EVENT, signOut)
    return () => window.removeEventListener(LOGOUT_EVENT, signOut)
  }, [])

  const logout = () => {
    token.clear()
    setSignedIn(false)
  }
  const Page = ROUTES[path] ?? NotFound

  return (
    <ToastProvider>
      {signedIn ? (
        <SummaryProvider>
          <Layout onLogout={logout}>
            <Page />
          </Layout>
        </SummaryProvider>
      ) : (
        <Login onLogin={() => setSignedIn(true)} />
      )}
    </ToastProvider>
  )
}
