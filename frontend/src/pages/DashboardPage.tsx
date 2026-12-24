import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { StatusPill } from '../components/StatusPill'

export default function DashboardPage() {
  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <PageHeader
        title="Market Dashboard"
        subtitle="Simulated Indian equity market overview and benchmark analytics."
        meta={<StatusPill tone="accent">NEXT STEP</StatusPill>}
      />

      <EmptyState
        title="Market Dashboard will be implemented in the next step"
        description="The authenticated terminal shell and API client are ready. Benchmark index tiles, sector performance, top movers, and TradingView Lightweight Charts will be wired to /api/market/dashboard and /api/market/indices/{symbol}/history next."
        badge={<StatusPill tone="warning">SHELL READY</StatusPill>}
      />
    </div>
  )
}
