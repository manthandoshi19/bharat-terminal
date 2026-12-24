interface ErrorBannerProps {
  title?: string
  message: string
  onRetry?: () => void
  onDismiss?: () => void
}

export function ErrorBanner({
  title = 'Request Failed',
  message,
  onRetry,
  onDismiss,
}: ErrorBannerProps) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 border border-loss/40 bg-loss/10 px-3.5 py-2.5 text-xs"
    >
      <div className="min-w-0 space-y-0.5">
        <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-loss">
          {title}
        </p>
        <p className="text-primary">{message}</p>
      </div>
      {(onRetry || onDismiss) && (
        <div className="flex shrink-0 items-center gap-2">
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="border border-loss/50 bg-surface px-2.5 py-1 font-mono text-[11px] text-primary transition-colors hover:bg-elevated"
            >
              Retry
            </button>
          )}
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              className="border border-hairline bg-surface px-2.5 py-1 font-mono text-[11px] text-secondary transition-colors hover:text-primary"
            >
              Dismiss
            </button>
          )}
        </div>
      )}
    </div>
  )
}
