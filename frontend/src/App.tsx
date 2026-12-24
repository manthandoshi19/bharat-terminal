import { Route, Routes } from 'react-router-dom'
import { AuthProvider, ProtectedRoute } from './hooks/useAuth'
import TerminalShell from './layouts/TerminalShell'
import DashboardPage from './pages/DashboardPage'
import LandingPage from './pages/LandingPage'
import ModulePlaceholderPage from './pages/ModulePlaceholderPage'
import NotFoundPage from './pages/NotFoundPage'

function LoginRoutePlaceholder() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas font-mono text-xs text-secondary">
      LOGIN ROUTE READY (UI PENDING NEXT STEP)
    </div>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/login" element={<LoginRoutePlaceholder />} />

        <Route element={<ProtectedRoute />}>
          <Route element={<TerminalShell />}>
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route
              path="/screener"
              element={
                <ModulePlaceholderPage
                  title="Market Screener"
                  description="Filter and sort simulated Indian equities by valuation, return ratios, and sector."
                />
              }
            />
            <Route
              path="/company"
              element={
                <ModulePlaceholderPage
                  title="Company Research"
                  description="Single-stock simulated fundamentals, key ratios, and historical OHLCV charts."
                />
              }
            />
            <Route
              path="/watchlist"
              element={
                <ModulePlaceholderPage
                  title="Watchlists"
                  description="User-scoped simulated stock watchlists and target price alert rules."
                />
              }
            />
            <Route
              path="/news"
              element={
                <ModulePlaceholderPage
                  title="News & Filings"
                  description="Simulated corporate announcements, exchange filings, and macro updates."
                />
              }
            />
            <Route
              path="/assistant"
              element={
                <ModulePlaceholderPage
                  title="AI Research Assistant"
                  description="Future OmniRoute-powered research synthesis workspace."
                />
              }
            />
          </Route>
        </Route>

        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </AuthProvider>
  )
}
