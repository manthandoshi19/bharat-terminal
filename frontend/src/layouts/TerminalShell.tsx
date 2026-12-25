import { Suspense, useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { SimulatedDataBadge } from '../components/SimulatedDataBadge'
import { useAuth } from '../hooks/useAuth'

interface NavItem {
  code: string
  label: string
  to: string
}

const NAV_ITEMS: readonly NavItem[] = [
  { code: '01', label: 'Dashboard', to: '/dashboard' },
  { code: '02', label: 'Market Screener', to: '/screener' },
  { code: '03', label: 'Company Research', to: '/company' },
  { code: '04', label: 'Watchlists', to: '/watchlist' },
  { code: '05', label: 'News & Filings', to: '/news' },
  { code: '06', label: 'AI Research Assistant', to: '/assistant' },
]

function resolvePageTitle(pathname: string): string {
  const match = NAV_ITEMS.find(
    (item) => pathname === item.to || pathname.startsWith(`${item.to}/`),
  )
  return match ? match.label : 'Workspace'
}

export default function TerminalShell() {
  const { user, logout } = useAuth()
  const [loggingOut, setLoggingOut] = useState(false)
  const [logoutFailed, setLogoutFailed] = useState(false)
  async function endSession(all: boolean) {
    setLoggingOut(true)
    setLogoutFailed(false)
    try {
      await logout(all)
    } catch {
      setLogoutFailed(true)
    } finally {
      setLoggingOut(false)
    }
  }
  const location = useLocation()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  const trigger = useRef<HTMLButtonElement>(null)
  const drawer = useRef<HTMLElement>(null)
  const [mobile, setMobile] = useState(() => window.matchMedia('(max-width: 47.999rem)').matches)

  useEffect(() => {
    const media = window.matchMedia('(max-width: 47.999rem)')
    const resize = () => {
      setMobile(media.matches)
      if (!media.matches) setMobileMenuOpen(false)
    }
    media.addEventListener('change', resize)
    return () => media.removeEventListener('change', resize)
  }, [])

  useEffect(() => {
    if (!mobileMenuOpen) return
    const opener = trigger.current
    const links = drawer.current!.querySelectorAll<HTMLElement>('button, a[href]')
    const first = links[0]
    const last = links[links.length - 1]
    first.focus()
    function handleKey(event: KeyboardEvent) {
      if (event.key === 'Escape') setMobileMenuOpen(false)
      if (event.key !== 'Tab') return
      if (document.activeElement === (event.shiftKey ? first : last)) {
        event.preventDefault()
        const target = event.shiftKey ? last : first
        target.focus()
      }
    }
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('keydown', handleKey)
      opener?.focus()
    }
  }, [mobileMenuOpen])

  const pageTitle = resolvePageTitle(location.pathname)
  const userIdentity = user?.full_name || user?.email || 'Authenticated User'

  const closeMobileMenu = () => {
    setMobileMenuOpen(false)
  }

  return (
    <div className="flex min-h-screen bg-canvas text-primary">
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 md:hidden"
          onClick={closeMobileMenu}
          aria-hidden="true"
        />
      )}

      <aside
        id="terminal-nav"
        ref={drawer}
        inert={mobile && !mobileMenuOpen}
        role={mobileMenuOpen ? 'dialog' : undefined}
        aria-modal={mobileMenuOpen || undefined}
        aria-label="Primary terminal navigation"
        className={`fixed inset-y-0 left-0 z-40 flex w-56 shrink-0 flex-col border-r border-hairline bg-surface transition-transform duration-150 md:static md:translate-x-0 ${
          mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-11 shrink-0 items-center justify-between border-b border-hairline px-4">
          <div className="min-w-0">
            <span className="block font-mono text-xs font-semibold tracking-[0.16em] text-accent">
              BHARAT TERMINAL
            </span>
          </div>
          <button
            type="button"
            onClick={closeMobileMenu}
            className="border border-hairline px-1.5 py-0.5 font-mono text-[10px] text-secondary hover:text-primary md:hidden"
            aria-label="Close navigation menu"
          >
            ESC
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto py-2">
          <div className="px-4 pb-1.5 pt-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-secondary">
            Modules
          </div>
          <ul className="space-y-0.5">
            {NAV_ITEMS.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  onClick={closeMobileMenu}
                  className={({ isActive }) =>
                    `flex items-center gap-2.5 border-l-2 px-3.5 py-2 text-xs font-medium transition-colors ${
                      isActive
                        ? 'border-accent bg-elevated text-primary'
                        : 'border-transparent text-secondary hover:bg-elevated/50 hover:text-primary'
                    }`
                  }
                >
                  <span className="font-mono text-[10px] text-secondary">
                    {item.code}
                  </span>
                  <span className="truncate">{item.label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>

        <div className="shrink-0 border-t border-hairline px-4 py-2.5">
          <p className="font-mono text-[10px] uppercase tracking-wider text-secondary">
            Research Prototype
          </p>
          <p className="mt-0.5 text-[11px] text-secondary">
            NSE / BSE Simulated Feed
          </p>
        </div>
      </aside>

      <div inert={mobileMenuOpen} className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-11 shrink-0 items-center justify-between gap-3 border-b border-hairline bg-surface px-4">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              ref={trigger}
              aria-controls="terminal-nav"
              aria-haspopup="dialog"
              onClick={() => setMobileMenuOpen(true)}
              className="border border-hairline bg-elevated px-2 py-1 font-mono text-[11px] text-primary hover:border-accent/50 md:hidden"
              aria-label="Open navigation menu"
              aria-expanded={mobileMenuOpen}
            >
              MENU
            </button>
            <div className="flex min-w-0 items-center gap-2 text-xs">
              <span className="hidden font-mono text-[11px] uppercase tracking-wider text-secondary sm:inline">
                Terminal
              </span>
              <span className="hidden text-secondary sm:inline">/</span>
              <span className="truncate font-semibold text-primary">
                {pageTitle}
              </span>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            <SimulatedDataBadge />
            <div
              className="hidden items-center gap-2 border-l border-hairline pl-3 sm:flex"
              title={user?.email}
            >
              <span className="max-w-40 truncate text-xs text-primary">
                {userIdentity}
              </span>
            </div>
            <button
              type="button"
              disabled={loggingOut}
              onClick={() => void endSession(false)}
              className="border border-hairline bg-elevated px-2.5 py-1 font-mono text-[11px] text-secondary transition-colors hover:border-loss/50 hover:text-primary"
            >
              Logout
            </button>
            <button type="button" disabled={loggingOut} onClick={() => void endSession(true)}
              className="text-[11px] text-secondary hover:text-primary">
              Logout all
            </button>
          </div>
        </header>

        {logoutFailed && <p role="alert" className="p-2 text-xs text-loss">
          Sign-out could not be confirmed. Check your connection and retry.
        </p>}
        <main className="flex-1 overflow-y-auto p-4 sm:p-5">
          <Suspense fallback={<span role="status" className="text-xs text-secondary">Loading module...</span>}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  )
}
