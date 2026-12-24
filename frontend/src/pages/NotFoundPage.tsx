import { Link } from 'react-router-dom'
import { EmptyState } from '../components/EmptyState'
import { StatusPill } from '../components/StatusPill'

export default function NotFoundPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
      <div className="w-full max-w-lg">
        <EmptyState
          title="Route not found"
          description="The requested terminal path does not exist. Return to the workspace dashboard or system landing page."
          badge={<StatusPill tone="negative">404</StatusPill>}
          action={
            <div className="flex flex-wrap gap-2">
              <Link
                to="/dashboard"
                className="border border-accent/50 bg-elevated px-3 py-1.5 font-mono text-[11px] text-primary transition-colors hover:bg-surface"
              >
                Open Dashboard
              </Link>
              <Link
                to="/"
                className="border border-hairline bg-surface px-3 py-1.5 font-mono text-[11px] text-secondary transition-colors hover:text-primary"
              >
                System Check
              </Link>
            </div>
          }
        />
      </div>
    </div>
  )
}
