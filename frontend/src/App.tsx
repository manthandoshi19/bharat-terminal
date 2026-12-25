import { lazy } from 'react'
import { Route, Routes } from 'react-router-dom'
import { AuthProvider, ProtectedRoute, PublicOnlyRoute } from './hooks/AuthProvider'
import TerminalShell from './layouts/TerminalShell'
import LandingPage from './pages/LandingPage'
import LoginPage from './pages/LoginPage'
import NotFoundPage from './pages/NotFoundPage'
import RegisterPage from './pages/RegisterPage'

const AssistantPage = lazy(() => import('./pages/AssistantPage'))
const CompanyPage = lazy(() => import('./pages/CompanyPage'))
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const NewsPage = lazy(() => import('./pages/NewsPage'))
const ScreenerPage = lazy(() => import('./pages/ScreenerPage'))
const WatchlistPage = lazy(() => import('./pages/WatchlistPage'))

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/" element={<LandingPage />} />

        <Route element={<PublicOnlyRoute />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
        </Route>

        <Route element={<ProtectedRoute />}>
          <Route element={<TerminalShell />}>
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/screener" element={<ScreenerPage />} />
            <Route path="/company" element={<CompanyPage />} />
            <Route path="/company/:symbol" element={<CompanyPage />} />
            <Route path="/watchlist" element={<WatchlistPage />} />
            <Route path="/news" element={<NewsPage />} />
            <Route path="/news/:newsId" element={<NewsPage />} />
            <Route path="/assistant" element={<AssistantPage />} />
          </Route>
        </Route>

        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </AuthProvider>
  )
}
