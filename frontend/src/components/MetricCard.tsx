import type { ReactNode } from 'react'

export type MetricTone = 'positive' | 'negative' | 'neutral'

interface MetricCardProps {
  label: string
  sublabel?: string
  value: string
  delta?: string
  tone?: MetricTone
  selected?: boolean
  onClick?: () => void
  badge?: ReactNode
}

const TONE_TEXT: Record<MetricTone, string> = {
  positive: 'text-gain',
  negative: 'text-loss',
  neutral: 'text-secondary',
}

export function MetricCard({
  label,
  sublabel,
  value,
  delta,
  tone = 'neutral',
  selected = false,
  onClick,
  badge,
}: MetricCardProps) {
  const baseClasses = `w-full border px-3.5 py-2.5 text-left transition-colors ${
    selected
      ? 'border-accent bg-elevated'
      : 'border-hairline bg-surface hover:bg-elevated/60'
  }`

  const content = (
    <>
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <span className="block truncate text-xs font-semibold tracking-wide text-primary">
            {label}
          </span>
          {sublabel && (
            <span className="block truncate font-mono text-[10px] text-secondary">
              {sublabel}
            </span>
          )}
        </div>
        {badge}
      </div>

      <div className="mt-2 flex items-baseline justify-between gap-2">
        <span className="font-mono text-base font-semibold tabular-nums text-primary">
          {value}
        </span>
        {delta !== undefined && (
          <span
            className={`font-mono text-xs font-medium tabular-nums ${TONE_TEXT[tone]}`}
          >
            {delta}
          </span>
        )}
      </div>
    </>
  )

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-pressed={selected}
        className={`${baseClasses} cursor-pointer`}
      >
        {content}
      </button>
    )
  }

  return <div className={baseClasses}>{content}</div>
}
