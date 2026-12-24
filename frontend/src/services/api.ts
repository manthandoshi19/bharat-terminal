import axios from 'axios'
import type { HealthResponse } from '../types/api'

export const API_BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

/**
 * Prototype-level JWT persistence in localStorage.
 * Limitation: tokens in localStorage are accessible to JavaScript and carry XSS
 * risks; a production deployment should move to HttpOnly, Secure cookies.
 */
const TOKEN_STORAGE_KEY = 'bharat_terminal_access_token'

type UnauthorizedHandler = () => void

let unauthorizedHandler: UnauthorizedHandler | null = null

export function registerUnauthorizedHandler(
  handler: UnauthorizedHandler | null,
): void {
  unauthorizedHandler = handler
}

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setStoredToken(token: string): void {
  try {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } catch {
    // Ignore storage quota/availability errors in restricted environments.
  }
}

export function clearStoredToken(): void {
  try {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // Ignore storage availability errors.
  }
}

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
})

api.interceptors.request.use((config) => {
  const token = getStoredToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

function isAuthCredentialEndpoint(url: string | undefined): boolean {
  if (!url) {
    return false
  }
  return url.includes('/api/auth/login') || url.includes('/api/auth/register')
}

api.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (
      axios.isAxiosError(error) &&
      error.response?.status === 401 &&
      !isAuthCredentialEndpoint(error.config?.url)
    ) {
      clearStoredToken()
      unauthorizedHandler?.()
    }
    return Promise.reject(error)
  },
)

export async function getHealth(): Promise<HealthResponse> {
  const { data } = await api.get<HealthResponse>('/api/health')
  return data
}

export default api
