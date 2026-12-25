import { Route, Routes } from 'react-router-dom'
import { AuthProvider, ProtectedRoute, PublicOnlyRoute } from './hooks/useAuth'
import TerminalShell from './layouts/TerminalShell'
import AssistantPage from './pages/AssistantPage'
import CompanyPage from './pages/CompanyPage'
import DashboardPage from './pages/DashboardPage'
import LandingPage from './pages/LandingPage'
import LoginPage from './pages/LoginPage'
import NewsPage from './pages/NewsPage'
import NotFoundPage from './pages/NotFoundPage'
import RegisterPage from './pages/RegisterPage'
import ScreenerPage from './pages/ScreenerPage'
import WatchlistPage from './pages/WatchlistPage'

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
