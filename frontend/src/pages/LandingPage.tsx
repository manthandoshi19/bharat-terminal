import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { SimulatedDataBadge } from '../components/SimulatedDataBadge'
import { API_BASE_URL, getHealth } from '../services/api'
import type { HealthResponse } from '../types/api'

type BackendState =
  | { kind: 'checking' }
  | { kind: 'online'; health: HealthResponse }
  | { kind: 'unreachable' }

const STACK = [
  'React',
  'TypeScript',
  'Vite',
  'Tailwind CSS',
  'React Router',
  'Axios',
  'TradingView Lightweight Charts',
] as const

export default function LandingPage() {
  const [backend, setBackend] = useState<BackendState>({ kind: 'checking' })

  useEffect(() => {
    let active = true

    getHealth()
      .then((health) => {
        if (active) setBackend({ kind: 'online', health })
      })
      .catch(() => {
        if (active) setBackend({ kind: 'unreachable' })
      })

    return () => {
      active = false
    }
  }, [])

  return (
    <div className="flex min-h-screen flex-col bg-canvas text-primary">
      <header className="flex h-11 shrink-0 items-center justify-between border-b border-hairline bg-surface px-4">
        <div className="flex items-baseline gap-3">
          <span className="font-mono text-xs font-semibold tracking-[0.18em] text-accent">
            BHARAT TERMINAL
          </span>
          <span className="hidden text-[11px] text-secondary sm:inline">
            Indian Equity Research Workspace
          </span>
        </div>
        <SimulatedDataBadge />
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-8">
        <section className="w-full max-w-2xl border border-hairline bg-surface">
          <div className="flex items-center justify-between border-b border-hairline px-5 py-2.5">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-secondary">
              Research prototype
            </span>
            <span className="font-mono text-[11px] text-secondary">
              SYSTEM CHECK
            </span>
          </div>

          <div className="space-y-6 p-5 sm:p-7">
            <div className="space-y-2">
              <h1 className="text-xl font-semibold tracking-tight text-primary">
                Indian equity research
              </h1>
              <p className="max-w-xl text-secondary">
                Explore simulated markets, company research and watchlists.{' '}
                <Link className="text-accent underline" to="/dashboard">Open terminal</Link>
              </p>
            </div>

            <dl className="grid gap-px border border-hairline bg-hairline sm:grid-cols-2">
              <div className="bg-surface px-4 py-3">
                <dt className="text-[11px] font-semibold uppercase tracking-wider text-secondary">
                  Frontend
                </dt>
                <dd className="mt-1 flex items-center gap-2 font-mono text-xs">
                  <span
                    className="size-1.5 rounded-full bg-gain"
                    aria-hidden="true"
                  />
                  <span className="text-gain">ONLINE</span>
                  <span className="text-secondary">React SPA via Vite</span>
                </dd>
              </div>

              <div className="bg-surface px-4 py-3">
                <dt className="text-[11px] font-semibold uppercase tracking-wider text-secondary">
                  Backend API
                </dt>
                <dd className="mt-1 flex items-center gap-2 font-mono text-xs">
                  {backend.kind === 'checking' && (
                    <>
                      <span
                        className="size-1.5 rounded-full bg-warning"
                        aria-hidden="true"
                      />
                      <span className="text-warning">CHECKING</span>
                    </>
                  )}
                  {backend.kind === 'online' && (
                    <>
                      <span
                        className="size-1.5 rounded-full bg-gain"
                        aria-hidden="true"
                      />
                      <span className="text-gain">ONLINE</span>
                      <span className="text-secondary">
                        {backend.health.application} &middot;{' '}
                        {backend.health.status}
                      </span>
                    </>
                  )}
                  {backend.kind === 'unreachable' && (
                    <>
                      <span
                        className="size-1.5 rounded-full bg-loss"
                        aria-hidden="true"
                      />
                      <span className="text-loss">UNREACHABLE</span>
                    </>
                  )}
                </dd>
              </div>
            </dl>

            {backend.kind === 'unreachable' && (
              <p className="border border-warning/30 bg-warning/5 px-3 py-2 font-mono text-[11px] leading-relaxed text-warning">
                Could not reach {API_BASE_URL}/api/health. Start the backend
                from <span className="text-primary">backend/</span> with{' '}
                <span className="text-primary">
                  uvicorn app.main:app --reload
                </span>
                .
              </p>
            )}

            <div>
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-secondary">
                Installed Frontend Stack
              </h2>
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {STACK.map((item) => (
                  <li
                    key={item}
                    className="border border-hairline bg-elevated px-2 py-1 font-mono text-[11px] text-primary"
                  >
                    {item}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>
      </main>

      <footer className="shrink-0 border-t border-hairline bg-surface px-4 py-2.5 text-center text-[11px] text-secondary">
        Prototype notice: all market, index, and corporate data shown in Bharat
        Terminal is simulated. Not a trading or brokerage platform.
      </footer>
    </div>
  )
}
