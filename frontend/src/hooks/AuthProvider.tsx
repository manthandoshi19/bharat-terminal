import { useEffect, useState, type ReactNode } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import axios from 'axios'
import { registerUnauthorizedHandler, restore, signOut } from '../services/api'
import { login, register } from '../services/authService'
import type { UserResponse } from '../types/auth'
import { AuthContext, useAuth } from './useAuth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserResponse | null>(null)
  const [isInitializing, setInitializing] = useState(true)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    registerUnauthorizedHandler(() => setUser(null))
    restore().then(data => {
      if (active) setUser(data.user)
    }).catch((error: unknown) => {
      if (active && !(axios.isAxiosError(error) && error.response?.status === 401)) setFailed(true)
    }).finally(() => {
      if (active) setInitializing(false)
    })
    return () => {
      active = false
      registerUnauthorizedHandler()
    }
  }, [attempt])

  return <AuthContext.Provider value={{
    user, isAuthenticated: !!user, isInitializing, register, logout: signOut,
    login: async payload => {
      const data = await login(payload)
      setUser(data.user)
      return data.user
    },
    failed, retry: () => { setInitializing(true); setFailed(false); setAttempt(n => n + 1) },
  }}>{children}</AuthContext.Provider>
}

function Restoring() {
  const { failed, retry } = useAuth()
  return <div className="flex min-h-screen items-center justify-center bg-canvas font-mono text-xs text-secondary">
    {failed ? <button onClick={retry}>Session unavailable. Retry connection</button> : 'RESTORING SESSION...'}
  </div>
}

export function ProtectedRoute() {
  const { isAuthenticated, isInitializing, failed } = useAuth()
  const location = useLocation()
  if (isInitializing || failed) return <Restoring />
  return isAuthenticated ? <Outlet /> : <Navigate to="/login" replace state={{ from: location }} />
}

export function PublicOnlyRoute() {
  const { isAuthenticated, isInitializing, failed } = useAuth()
  if (isInitializing || failed) return <Restoring />
  return isAuthenticated ? <Navigate to="/dashboard" replace /> : <Outlet />
}
