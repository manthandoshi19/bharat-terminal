import type { ReactNode } from 'react'

export type StatusTone = 'neutral' | 'positive' | 'negative' | 'warning' | 'accent'

interface StatusPillProps {
  tone?: StatusTone
  children: ReactNode
  className?: string
}

const TONE_CLASSES: Record<StatusTone, string> = {
  neutral: 'border-hairline bg-elevated text-secondary',
  positive: 'border-gain/40 bg-gain/10 text-gain',
  negative: 'border-loss/40 bg-loss/10 text-loss',
  warning: 'border-warning/40 bg-warning/10 text-warning',
  accent: 'border-accent/40 bg-accent/10 text-accent',
}

export function StatusPill({
  tone = 'neutral',
  children,
  className = '',
}: StatusPillProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 border px-2 py-0.5 font-mono text-[11px] font-medium tracking-wide ${TONE_CLASSES[tone]} ${className}`.trim()}
    >
      {children}
    </span>
  )
}
