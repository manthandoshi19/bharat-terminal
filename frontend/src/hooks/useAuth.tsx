import { createContext, useContext } from 'react'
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
  logout: (all?: boolean) => Promise<void>
  failed: boolean
  retry: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}
