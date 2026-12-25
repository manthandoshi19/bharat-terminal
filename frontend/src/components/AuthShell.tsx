import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { SimulatedDataBadge } from './SimulatedDataBadge'

interface AuthShellProps {
  title: string
  subtitle: string
  children: ReactNode
  footer?: ReactNode
}

export function AuthShell({ title, subtitle, children, footer }: AuthShellProps) {
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-primary">
      <header className="flex h-11 shrink-0 items-center justify-between border-b border-hairline bg-surface px-4">
        <Link
          to="/"
          className="font-mono text-xs font-semibold tracking-[0.18em] text-accent transition-colors hover:text-primary"
        >
          BHARAT TERMINAL
        </Link>
        <SimulatedDataBadge />
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-8">
        <section className="w-full max-w-md border border-hairline bg-surface">
          <div className="flex items-center justify-between border-b border-hairline px-5 py-2.5">
            <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-secondary">
              Terminal Access
            </span>
            <span className="font-mono text-[10px] text-secondary">
              JWT SESSION
            </span>
          </div>

          <div className="space-y-5 p-5 sm:p-6">
            <div className="space-y-1">
              <h1 className="text-lg font-semibold tracking-tight text-primary">
                {title}
              </h1>
              <p className="text-xs text-secondary">{subtitle}</p>
            </div>

            {children}

            {footer && (
              <div className="border-t border-hairline pt-4 text-xs text-secondary">
                {footer}
              </div>
            )}
          </div>
        </section>
      </main>

      <footer className="shrink-0 border-t border-hairline bg-surface px-4 py-2.5 text-center text-[11px] text-secondary">
        Simulated-data research prototype. Not a live trading or brokerage
        platform.
      </footer>
    </div>
  )
}
