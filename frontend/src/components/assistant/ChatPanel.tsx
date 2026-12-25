import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react'
import type { AIMessageResponse } from '../../types/assistant'
import { formatDateTime } from '../../utils/format'
import { EmptyState } from '../EmptyState'
import { ErrorBanner } from '../ErrorBanner'
import { SimulatedDataBadge } from '../SimulatedDataBadge'
import { MarkdownMessage } from './MarkdownMessage'

interface ChatPanelProps {
  conversationTitle: string | null
  messages: AIMessageResponse[]
  isLoadingHistory: boolean
  historyError: string | null
  isSending: boolean
  mutationBusy: boolean
  sendError: string | null
  failedMessage: string | null
  activeModel: string | null
  onRetryLoadHistory: () => void
  onSendMessage: (message: string) => Promise<boolean>
  onRetrySend: () => Promise<boolean>
  onDismissSendError: () => void
}

const MAX_MESSAGE_LENGTH = 2000

export function ChatPanel({
  conversationTitle,
  messages,
  isLoadingHistory,
  historyError,
  isSending,
  mutationBusy,
  sendError,
  failedMessage,
  activeModel,
  onRetryLoadHistory,
  onSendMessage,
  onRetrySend,
  onDismissSendError,
}: ChatPanelProps) {
  const [draft, setDraft] = useState('')
  const [validationError, setValidationError] = useState<string | null>(null)
  const bottomRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages.length, isSending])

  const submitDraft = async () => {
    if (isSending) {
      return
    }
    const trimmed = draft.trim()
    if (!trimmed) {
      setValidationError('Enter a research question before sending.')
      return
    }
    if (trimmed.length > MAX_MESSAGE_LENGTH) {
      setValidationError(
        `Message must be at most ${MAX_MESSAGE_LENGTH} characters.`,
      )
      return
    }
    setValidationError(null)
    const ok = await onSendMessage(trimmed)
    if (ok) {
      setDraft((current) => current === draft ? '' : current)
    }
  }

  const handleFormSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void submitDraft()
  }

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault()
      void submitDraft()
    }
  }

  return (
    <section
      aria-label="AI Research Assistant chat"
      className="flex h-full min-h-[540px] flex-col border border-hairline bg-surface"
    >
      {/* Conversation & simulated-data header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline bg-elevated/50 px-3.5 py-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-mono text-[10px] uppercase tracking-wider text-secondary">
              Thread
            </span>
            <span className="truncate text-xs font-semibold text-primary">
              {conversationTitle ?? 'New Research Conversation'}
            </span>
          </div>
          <p className="mt-0.5 text-[11px] text-secondary">
            Grounded in Bharat Terminal simulated market, OHLCV, index, and
            news records — not live market data.
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {activeModel && (
            <span className="border border-hairline bg-canvas px-2 py-0.5 font-mono text-[10px] text-secondary">
              {activeModel}
            </span>
          )}
          <SimulatedDataBadge />
        </div>
      </div>

      {/* Message list */}
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {isLoadingHistory ? (
          <div className="space-y-3">
            {[1, 2, 3].map((item) => (
              <div
                key={item}
                className="h-20 animate-pulse border border-hairline bg-elevated/40"
              />
            ))}
          </div>
        ) : historyError ? (
          <ErrorBanner
            title="Unable to Load Conversation"
            message={historyError}
            onRetry={isSending || mutationBusy ? undefined : onRetryLoadHistory}
          />
        ) : messages.length === 0 ? (
          <EmptyState
            badge={<SimulatedDataBadge />}
            title="Bharat Terminal AI Research Assistant"
            description="Ask about companies, valuation metrics, recent simulated price history, market indices, or news and filings stored in the terminal database. Responses distinguish database facts from analytical commentary."
          />
        ) : (
          messages.map((msg) => {
            const isUser = msg.role === 'user'
            return (
              <article
                key={msg.id}
                className={
                  isUser
                    ? 'ml-auto max-w-3xl border border-accent/35 bg-elevated px-3.5 py-2.5'
                    : 'mr-auto max-w-4xl border border-hairline bg-canvas/70 px-3.5 py-3'
                }
              >
                <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 border-b border-hairline/70 pb-1">
                  <span
                    className={`font-mono text-[10px] font-semibold uppercase tracking-wider ${
                      isUser ? 'text-accent' : 'text-primary'
                    }`}
                  >
                    {isUser ? 'You' : 'AI Research Assistant'}
                  </span>
                  <div className="flex items-center gap-2 font-mono text-[10px] text-secondary">
                    {!isUser && (
                      <span className="text-warning">SIMULATED CONTEXT</span>
                    )}
                    <span>{formatDateTime(msg.created_at)}</span>
                  </div>
                </div>

                {isUser ? (
                  <p className="whitespace-pre-wrap text-xs leading-relaxed text-primary">
                    {msg.content}
                  </p>
                ) : (
                  <MarkdownMessage content={msg.content} />
                )}
              </article>
            )
          })
        )}

        {isSending && (
          <div
            role="status"
            aria-live="polite"
            className="mr-auto flex max-w-xl items-center gap-2.5 border border-hairline bg-canvas/70 px-3.5 py-2.5 text-xs text-secondary"
          >
            <span className="inline-block size-2 animate-pulse rounded-full bg-accent" />
            <span>
              Querying simulated database context and waiting for Gemini
              response...
            </span>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Send error banner */}
      {sendError && (
        <div className="border-t border-hairline px-3.5 pt-2.5">
          <ErrorBanner
            title="Assistant Request Failed"
            message={sendError}
            onRetry={failedMessage && !isSending && !mutationBusy && !isLoadingHistory && !historyError ? () => {
              const retried = failedMessage
              void onRetrySend().then((ok) => {
                if (ok) setDraft((current) => current.trim() === retried ? '' : current)
              })
            } : undefined}
            onDismiss={onDismissSendError}
          />
        </div>
      )}

      {/* Composer */}
      <form
        onSubmit={handleFormSubmit}
        className="border-t border-hairline bg-elevated/40 p-3"
      >
        <label htmlFor="assistant-message-input" className="sr-only">
          Research question
        </label>
        <textarea
          id="assistant-message-input"
          rows={3}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value)
            if (validationError) {
              setValidationError(null)
            }
          }}
          onKeyDown={handleKeyDown}
          maxLength={MAX_MESSAGE_LENGTH}
          disabled={isSending || isLoadingHistory || mutationBusy || !!historyError}
          placeholder="Ask about a company, valuation ratios, simulated OHLCV bars, indices, or filings (Enter to send, Shift+Enter for new line)..."
          className="w-full resize-y border border-hairline bg-canvas px-3 py-2 text-xs leading-relaxed text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
        />

        {validationError && (
          <p className="mt-1 text-[11px] text-loss">{validationError}</p>
        )}

        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[10px] text-secondary">
            Enter to send · Shift+Enter for new line · {draft.length}/
            {MAX_MESSAGE_LENGTH}
          </span>
          <button
            type="submit"
            disabled={isSending || isLoadingHistory || mutationBusy || !!historyError || !draft.trim()}
            className="border border-accent/60 bg-accent/15 px-3.5 py-1.5 font-mono text-[11px] font-medium text-accent transition-colors hover:bg-accent/25 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isSending ? 'Generating...' : 'Send'}
          </button>
        </div>
      </form>
    </section>
  )
}
