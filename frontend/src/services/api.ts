import axios, { type InternalAxiosRequestConfig } from 'axios'
import type { HealthResponse } from '../types/api'
import type { TokenResponse, UserLoginRequest } from '../types/auth'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const origin = new URL(API_BASE_URL, location.href).origin
const api = axios.create({ baseURL: API_BASE_URL, timeout: 10000 })

let current: TokenResponse | null = null
let generation = 0
let refreshing: Promise<TokenResponse> | undefined
let signingOut = false
let onEnd: (() => void) | undefined
const events = typeof BroadcastChannel === 'function' ? new BroadcastChannel('bt-auth') : null

try {
  localStorage.removeItem('bharat_terminal_access_token')
} catch { /* Storage can be disabled. */ }

export function registerUnauthorizedHandler(handler?: () => void) {
  onEnd = handler
}

function clear() {
  generation++
  current = null
  onEnd?.()
}

if (events) {
  events.onmessage = ({ data }) => {
    if (!current) return
    if (data?.ended === current.session_id ||
        (data?.started && data.started !== current.session_id)) clear()
  }
}

// Serialize Set-Cookie responses across tabs. Each queued operation reads
// the latest browser cookie only after the preceding response completes.
function exclusive<T>(work: () => Promise<T>): Promise<T> {
  if (!navigator.locks) return Promise.reject(new Error('Web Locks require a secure browser context'))
  return navigator.locks.request('bt-auth-cookie', work)
}

export function signIn(payload: UserLoginRequest) {
  return exclusive(async () => {
    const { data } = await api.post<TokenResponse>('/api/auth/login', payload)
    generation++
    current = data
    events?.postMessage({ started: data.session_id })
    return data
  })
}

function sessionHeaders() {
  return current ? { 'X-Session-ID': current.session_id } : {}
}

export function restore() {
  if (signingOut) return Promise.reject(new Error('Signing out'))
  if (refreshing) return refreshing
  const start = generation
  refreshing = exclusive(async () => {
    if (start !== generation) throw new Error('Session changed')
    const { data } = await api.post<TokenResponse>('/api/auth/refresh', null, { headers: sessionHeaders() })
    if (start !== generation) throw new Error('Session changed')
    current = data
    return data
  }).catch((error: unknown) => {
    if (start === generation && axios.isAxiosError(error) && error.response?.status === 401) clear()
    throw error
  }).finally(() => { refreshing = undefined })
  return refreshing
}

export async function signOut(all = false) {
  if (signingOut || !current) return
  signingOut = true
  const id = current.session_id
  generation++
  try {
    await exclusive(async () => {
      try {
        await api.post(all ? '/api/auth/logout-all' : '/api/auth/logout', null,
          { headers: { 'X-Session-ID': id } })
      } catch (error) {
        if (!axios.isAxiosError(error) || error.response?.status !== 401) throw error
        if (all) throw new Error('Sign in again to sign out everywhere')
      }
      events?.postMessage({ ended: id })
      clear()
    })
  } finally {
    signingOut = false
  }
}

interface BoundRequest extends InternalAxiosRequestConfig {
  retried?: boolean
  generation?: number
}

api.interceptors.request.use((config: BoundRequest) => {
  if (new URL(api.getUri(config), location.href).origin !== origin) {
    throw new Error('Unexpected API origin')
  }
  if (config.generation !== undefined && config.generation !== generation) {
    throw new Error('Session changed')
  }
  if (config.url?.startsWith('/api/auth/') && config.url !== '/api/auth/me') {
    config.withCredentials = true
    config.headers.set('X-CSRF', '1')
  } else if (current) {
    config.generation = generation
    config.headers.set('Authorization', 'Bearer ' + current.access_token)
  }
  return config
})

api.interceptors.response.use(response => response, async (error: unknown) => {
  if (!axios.isAxiosError(error) || error.response?.status !== 401) throw error
  const config = error.config as BoundRequest | undefined
  if (!config || !current || config.generation !== generation || config.retried || signingOut) throw error
  // A bearer challenge is emitted before business handlers run. Never
  // replay ambiguous mutations, transport failures or provider failures.
  if (config.method !== 'get' && error.response.headers['www-authenticate'] !== 'Bearer') throw error
  config.retried = true
  if (config.headers.get('Authorization') === 'Bearer ' + current.access_token) await restore()
  if (!current || generation !== config.generation) throw error
  return api.request(config)
})

export async function getHealth(): Promise<HealthResponse> {
  const { data } = await api.get<HealthResponse>('/api/health')
  return data
}

export default api
