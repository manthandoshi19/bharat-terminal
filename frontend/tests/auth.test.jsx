import React, { StrictMode } from 'react'
import { beforeEach, afterEach, expect, it, vi } from 'vitest'
import TerminalShell from '../src/layouts/TerminalShell'
import { render, screen, act, fireEvent } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { AxiosError } from 'axios'
import api, { restore, signIn, signOut } from '../src/services/api'
import { AuthProvider, ProtectedRoute } from '../src/hooks/AuthProvider'

const body = { user: { id: 1 }, session_id: 'first', access_token: 'synthetic' }
const ok = (config, data = body) => ({ config, data, status: 200, headers: {} })
function denied(config) {
  throw new AxiosError('Rejected', undefined, config, undefined, { status: 401, headers: {} })
}
let adapter
beforeEach(() => {
  let queue = Promise.resolve()
  Object.defineProperty(navigator, 'locks', { configurable: true, value: {
    request: vi.fn((_, fn) => {
      const task = queue.then(fn)
      queue = task.catch(() => {})
      return task
    }),
  } })
  adapter = vi.fn(async config => ok(config))
  api.defaults.adapter = adapter
})
afterEach(async () => {
  api.defaults.adapter = async config => ok(config)
  await act(async () => signOut())
})

function mount() {
  render(<StrictMode><MemoryRouter><AuthProvider><Routes>
    <Route element={<ProtectedRoute />}><Route path="/" element={<div>Private</div>} /></Route>
    <Route path="/login" element={<div>Public</div>} />
  </Routes></AuthProvider></MemoryRouter></StrictMode>)
}

it('restores once under StrictMode without flashing protected content', async () => {
  mount()
  expect(screen.queryByText('Private')).toBeNull()
  await screen.findByText('Private')
  expect(adapter).toHaveBeenCalledTimes(1)
  expect(adapter.mock.calls[0][0].withCredentials).toBe(true)
  expect(adapter.mock.calls[0][0].headers.get('X-CSRF')).toBe('1')
})

it('redirects an invalid session without retrying refresh', async () => {
  adapter.mockImplementation(denied)
  mount()
  await screen.findByText('Public')
  expect(adapter).toHaveBeenCalledTimes(1)
})

it('offers recovery for network failure', async () => {
  adapter.mockRejectedValueOnce(new AxiosError('offline'))
  mount()
  await screen.findByText(/Retry connection/)
  expect(screen.queryByText('Public')).toBeNull()
})

it('logs in and out without browser token storage', async () => {
  await signIn({})
  expect(localStorage.length).toBe(0)
  await signOut(true)
  await api.get('/api/auth/me')
  expect(adapter.mock.calls[1][0].url).toBe('/api/auth/logout-all')
  expect(adapter.mock.calls[2][0].headers.has('Authorization')).toBe(false)
})

it('shares a single rotation and retries each read only once', async () => {
  await signIn({})
  adapter.mockClear().mockImplementation(async config => {
    if (config.url.endsWith('/refresh')) return ok(config)
    return denied(config)
  })
  const results = await Promise.allSettled([api.get('/a'), api.get('/b')])
  expect(results.every(r => r.status === 'rejected')).toBe(true)
  expect(adapter.mock.calls.filter(([c]) => c.url.endsWith('/refresh'))).toHaveLength(1)
  expect(adapter).toHaveBeenCalledTimes(5)
})

it('does not replay ambiguous mutations or login failures', async () => {
  await signIn({})
  adapter.mockClear().mockImplementation(denied)
  await expect(api.post('/api/watchlists')).rejects.toThrow()
  await expect(signIn({})).rejects.toThrow()
  expect(adapter).toHaveBeenCalledTimes(2)
})

it('rejects late refresh and queues logout on the same cross-tab lock', async () => {
  await signIn({})
  const pending = Promise.withResolvers()
  adapter.mockImplementationOnce(config => pending.promise.then(() => ok(config)))
  const rotating = restore().catch(() => null)
  await vi.waitFor(() => expect(adapter).toHaveBeenCalledTimes(2))
  const ending = signOut()
  pending.resolve()
  expect(await rotating).toBeNull()
  await ending
  expect(new Set(navigator.locks.request.mock.calls.map(([name]) => name)).size).toBe(1)
  await api.get('/api/auth/me')
  expect(adapter.mock.calls.at(-1)[0].headers.has('Authorization')).toBe(false)
})

it('blocks unrelated origins before the adapter', async () => {
  await signIn({})
  await expect(api.get('https://unrelated.example/api')).rejects.toThrow('origin')
  expect(adapter).toHaveBeenCalledTimes(1)
})

it('propagates a failed rotation once and clears authorization', async () => {
  await signIn({})
  adapter.mockClear().mockImplementation(denied)
  await expect(api.get('/a')).rejects.toThrow()
  await expect(api.get('/b')).rejects.toThrow()
  expect(adapter).toHaveBeenCalledTimes(3)
  expect(adapter.mock.calls.at(-1)[0].headers.has('Authorization')).toBe(false)
})


it('traps focus, handles Escape, navigation and backdrop dismissal', async () => {
  window.matchMedia = () => ({ matches: true, addEventListener() {}, removeEventListener() {} })
  render(<MemoryRouter><AuthProvider><TerminalShell /></AuthProvider></MemoryRouter>)
  const trigger = screen.getByLabelText('Open navigation menu')
  fireEvent.click(trigger)
  const close = screen.getByLabelText('Close navigation menu')
  expect(document.activeElement).toBe(close)
  fireEvent.keyDown(close, { key: 'Tab', shiftKey: true })
  expect(document.activeElement.textContent).toContain('AI Research Assistant')
  fireEvent.keyDown(document.activeElement, { key: 'Tab' })
  expect(document.activeElement).toBe(close)
  fireEvent.keyDown(close, { key: 'Escape' })
  expect(document.activeElement).toBe(trigger)
  fireEvent.click(trigger)
  fireEvent.click(screen.getByText('Market Screener'))
  expect(trigger.getAttribute('aria-expanded')).toBe('false')
  fireEvent.click(trigger)
  fireEvent.click(screen.getByRole('dialog').previousElementSibling)
  expect(document.activeElement).toBe(trigger)
  await act(async () => {})
})


it('serializes two independent tab clients against the same cookie lock', async () => {
  vi.resetModules()
  const tab = await import('../src/services/api')
  const pending = Promise.withResolvers()
  adapter.mockImplementationOnce(config => pending.promise.then(() => ok(config)))
  tab.default.defaults.adapter = adapter
  const first = restore()
  const second = tab.restore()
  await vi.waitFor(() => expect(navigator.locks.request).toHaveBeenCalledTimes(2))
  await vi.waitFor(() => expect(adapter).toHaveBeenCalledTimes(1))
  pending.resolve()
  await Promise.all([first, second])
  expect(adapter).toHaveBeenCalledTimes(2)
  await tab.signOut()
})
