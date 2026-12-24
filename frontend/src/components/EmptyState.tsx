import type { ReactNode } from 'react'

interface EmptyStateProps {
  title: string
  description: string
  badge?: ReactNode
  action?: ReactNode
}

export function EmptyState({
  title,
  description,
  badge,
  action,
}: EmptyStateProps) {
  return (
    <div className="flex flex-col items-start justify-center gap-3 border border-hairline bg-surface p-6">
      {badge}
      <div className="space-y-1">
        <h2 className="text-sm font-semibold text-primary">{title}</h2>
        <p className="max-w-xl text-xs leading-relaxed text-secondary">
          {description}
        </p>
      </div>
      {action && <div className="pt-1">{action}</div>}
    </div>
  )
}
