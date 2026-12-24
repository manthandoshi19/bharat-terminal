import { Link } from 'react-router-dom'
import { EmptyState } from '../components/EmptyState'
import { PageHeader } from '../components/PageHeader'
import { StatusPill } from '../components/StatusPill'

interface ModulePlaceholderPageProps {
  title: string
  description: string
}

export default function ModulePlaceholderPage({
  title,
  description,
}: ModulePlaceholderPageProps) {
  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <PageHeader
        title={title}
        subtitle={description}
        meta={<StatusPill tone="neutral">PENDING</StatusPill>}
      />

      <EmptyState
        title="Coming in a later phase"
        description={`The ${title} module is not implemented yet. Navigation and authentication are active so this route is ready for implementation in its scheduled step.`}
        badge={<StatusPill tone="warning">COMING SOON</StatusPill>}
        action={
          <Link
            to="/dashboard"
            className="inline-block border border-hairline bg-elevated px-3 py-1.5 font-mono text-[11px] text-primary transition-colors hover:border-accent/50"
          >
            Return to Dashboard
          </Link>
        }
      />
    </div>
  )
}
