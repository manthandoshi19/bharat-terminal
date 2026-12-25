import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import {
  clearStoredToken,
  getStoredToken,
  registerUnauthorizedHandler,
  setStoredToken,
} from '../services/api'
import * as authService from '../services/authService'
import type {
  UserLoginRequest,
  UserRegisterRequest,
  UserResponse,
} from '../types/auth'

interface AuthContextValue {
  user: UserResponse | null
  isAuthenticated: boolean
  isInitializing: boolean
  login: (payload: UserLoginRequest) => Promise<UserResponse>
  register: (payload: UserRegisterRequest) => Promise<UserResponse>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserResponse | null>(null)
  const [isInitializing, setIsInitializing] = useState<boolean>(
    () => getStoredToken() !== null,
  )

  const handleUnauthorized = useCallback(() => {
    clearStoredToken()
    setUser(null)
    setIsInitializing(false)
  }, [])

  useEffect(() => {
    registerUnauthorizedHandler(handleUnauthorized)
    return () => {
      registerUnauthorizedHandler(null)
    }
  }, [handleUnauthorized])

  useEffect(() => {
    const token = getStoredToken()
    if (!token) {
      return
    }

    let active = true
    authService
      .getCurrentUser()
      .then((currentUser) => {
        if (active) {
          setUser(currentUser)
        }
      })
      .catch(() => {
        if (active) {
          clearStoredToken()
          setUser(null)
        }
      })
      .finally(() => {
        if (active) {
          setIsInitializing(false)
        }
      })

    return () => {
      active = false
    }
  }, [])

  const login = useCallback(async (payload: UserLoginRequest) => {
    const response = await authService.login(payload)
    setStoredToken(response.access_token)
    setUser(response.user)
    return response.user
  }, [])

  const register = useCallback(async (payload: UserRegisterRequest) => {
    return authService.register(payload)
  }, [])

  /**
   * Clears the client-side JWT and user state.
   * Limitation: backend JWTs are stateless HS256 tokens and remain valid until
   * their expiration timestamp because no server-side blocklist is implemented.
   */
  const logout = useCallback(() => {
    clearStoredToken()
    setUser(null)
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: user !== null,
      isInitializing,
      login,
      register,
      logout,
    }),
    [user, isInitializing, login, register, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}

export function ProtectedRoute() {
  const { isAuthenticated, isInitializing } = useAuth()
  const location = useLocation()

  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas font-mono text-xs text-secondary">
        RESTORING SESSION...
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />
  }

  return <Outlet />
}

export function PublicOnlyRoute() {
  const { isAuthenticated, isInitializing } = useAuth()

  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas font-mono text-xs text-secondary">
        RESTORING SESSION...
      </div>
    )
  }

  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />
  }

  return <Outlet />
}
