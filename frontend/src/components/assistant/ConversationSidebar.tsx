import { useState, type FormEvent } from 'react'
import type { ConversationSummary } from '../../types/assistant'
import { formatDateTime } from '../../utils/format'
import { ErrorBanner } from '../ErrorBanner'

interface ConversationSidebarProps {
  conversations: ConversationSummary[]
  selectedId: number | null
  isLoading: boolean
  error: string | null
  actionError: string | null
  busyConversationId: number | null
  isCreating: boolean
  locked: boolean
  onRetry: () => void
  onDismissActionError: () => void
  onSelectConversation: (conversationId: number) => void
  onStartNewChat: () => void
  onCreateConversation: (title: string) => Promise<boolean>
  onRenameConversation: (
    conversationId: number,
    title: string,
  ) => Promise<boolean>
  onDeleteConversation: (conversationId: number) => Promise<boolean>
}

const MAX_TITLE_LENGTH = 160

export function ConversationSidebar({
  conversations,
  selectedId,
  isLoading,
  error,
  actionError,
  busyConversationId,
  isCreating,
  locked,
  onRetry,
  onDismissActionError,
  onSelectConversation,
  onStartNewChat,
  onCreateConversation,
  onRenameConversation,
  onDeleteConversation,
}: ConversationSidebarProps) {
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [createValidationError, setCreateValidationError] = useState<
    string | null
  >(null)

  const [editingId, setEditingId] = useState<number | null>(null)
  const [editingTitle, setEditingTitle] = useState('')
  const [editValidationError, setEditValidationError] = useState<string | null>(
    null,
  )

  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null)

  function resetAction() {
    setConfirmDeleteId(null)
    setEditingId(null)
    setShowCreateForm(false)
    onDismissActionError()
  }

  const handleCreateSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (locked) return
    const trimmed = newTitle.trim()
    if (!trimmed) {
      setCreateValidationError('Title cannot be blank.')
      return
    }
    if (trimmed.length > MAX_TITLE_LENGTH) {
      setCreateValidationError(
        `Title must be at most ${MAX_TITLE_LENGTH} characters.`,
      )
      return
    }
    setCreateValidationError(null)
    const ok = await onCreateConversation(trimmed)
    if (ok) {
      setNewTitle('')
      setShowCreateForm(false)
    }
  }

  const startEditing = (conv: ConversationSummary) => {
    resetAction()
    setEditValidationError(null)
    setEditingId(conv.id)
    setEditingTitle(conv.title)
  }

  const handleRenameSubmit = async (
    event: FormEvent<HTMLFormElement>,
    conversationId: number,
  ) => {
    event.preventDefault()
    if (locked) return
    const trimmed = editingTitle.trim()
    if (!trimmed) {
      setEditValidationError('Title cannot be blank.')
      return
    }
    if (trimmed.length > MAX_TITLE_LENGTH) {
      setEditValidationError(
        `Title must be at most ${MAX_TITLE_LENGTH} characters.`,
      )
      return
    }
    setEditValidationError(null)
    const ok = await onRenameConversation(conversationId, trimmed)
    if (ok) {
      setEditingId(null)
      setEditingTitle('')
    }
  }

  return (
    <aside
      aria-label="Assistant conversations"
      className="flex h-full flex-col border border-hairline bg-surface"
    >
      <div className="flex items-center justify-between gap-2 border-b border-hairline px-3 py-2.5">
        <div className="min-w-0">
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-secondary">
            Conversations
          </h2>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            disabled={locked}
            onClick={() => {
              resetAction()
              setShowCreateForm(!showCreateForm)
              setCreateValidationError(null)
            }}
            className="border border-hairline bg-elevated px-2 py-1 font-mono text-[10px] text-secondary transition-colors hover:border-accent/50 hover:text-primary"
            title="Create an empty named conversation"
          >
            {showCreateForm ? 'Close' : '+ Named'}
          </button>
          <button
            type="button"
            disabled={locked}
            onClick={() => { resetAction(); onStartNewChat() }}
            className="border border-accent/50 bg-accent/10 px-2 py-1 font-mono text-[10px] font-medium text-accent transition-colors hover:bg-accent/20"
          >
            New Chat
          </button>
        </div>
      </div>

      {showCreateForm && (
        <form
          onSubmit={(e) => void handleCreateSubmit(e)}
          className="space-y-2 border-b border-hairline bg-elevated/60 p-2.5"
        >
          <label
            htmlFor="new-conversation-title"
            className="block font-mono text-[10px] uppercase tracking-wider text-secondary"
          >
            New Conversation Title
          </label>
          <input
            id="new-conversation-title"
            type="text"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            maxLength={MAX_TITLE_LENGTH}
            placeholder="e.g. IT Sector Q4 Notes"
            disabled={locked}
            className="w-full border border-hairline bg-canvas px-2.5 py-1.5 text-xs text-primary placeholder:text-secondary/60 focus:border-accent focus:outline-none disabled:opacity-60"
          />
          {createValidationError && (
            <p className="text-[11px] text-loss">{createValidationError}</p>
          )}
          <div className="flex items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={() => {
                resetAction()
                setCreateValidationError(null)
              }}
              disabled={locked}
              className="border border-hairline bg-surface px-2 py-1 font-mono text-[10px] text-secondary hover:text-primary disabled:opacity-60"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={locked}
              className="border border-accent/50 bg-accent/15 px-2.5 py-1 font-mono text-[10px] font-medium text-accent hover:bg-accent/25 disabled:opacity-60"
            >
              {isCreating ? 'Creating...' : 'Create'}
            </button>
          </div>
        </form>
      )}

      {actionError && (
        <div className="border-b border-hairline p-2">
          <ErrorBanner
            title="Conversation Action"
            message={actionError}
            onDismiss={onDismissActionError}
          />
        </div>
      )}

      <div className="flex-1 overflow-y-auto">
        {isLoading ? (
          <div className="space-y-2 p-3">
            {[1, 2, 3].map((row) => (
              <div
                key={row}
                className="h-12 animate-pulse border border-hairline bg-elevated/50"
              />
            ))}
          </div>
        ) : error ? (
          <div className="p-3">
            <ErrorBanner
              title="Failed to Load"
              message={error}
              onRetry={locked ? undefined : onRetry}
            />
          </div>
        ) : conversations.length === 0 ? (
          <div className="p-4 text-xs text-secondary">
            <p className="font-medium text-primary">No conversations yet.</p>
            <p className="mt-1 leading-relaxed">
              Send a message to start a new research thread, or create a named
              conversation above.
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-hairline">
            {conversations.map((conv) => {
              const isSelected = conv.id === selectedId
              const isBusy = busyConversationId === conv.id
              const isEditing = editingId === conv.id
              const isConfirmingDelete = confirmDeleteId === conv.id

              return (
                <li
                  key={conv.id}
                  className={`border-l-2 transition-colors ${
                    isSelected
                      ? 'border-accent bg-elevated'
                      : 'border-transparent hover:bg-elevated/40'
                  }`}
                >
                  {isEditing ? (
                    <form
                      onSubmit={(e) => void handleRenameSubmit(e, conv.id)}
                      className="space-y-1.5 p-2.5"
                    >
                      <input
                        type="text"
                        value={editingTitle}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        maxLength={MAX_TITLE_LENGTH}
                        disabled={locked}
                        aria-label="Rename conversation title"
                        className="w-full border border-hairline bg-canvas px-2 py-1 text-xs text-primary focus:border-accent focus:outline-none disabled:opacity-60"
                      />
                      {editValidationError && (
                        <p className="text-[11px] text-loss">
                          {editValidationError}
                        </p>
                      )}
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            resetAction()
                            setEditValidationError(null)
                          }}
                          disabled={locked}
                          className="border border-hairline bg-surface px-2 py-0.5 font-mono text-[10px] text-secondary hover:text-primary"
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          disabled={locked}
                          className="border border-accent/50 bg-accent/15 px-2 py-0.5 font-mono text-[10px] text-accent hover:bg-accent/25 disabled:opacity-60"
                        >
                          {isBusy ? 'Saving...' : 'Save'}
                        </button>
                      </div>
                    </form>
                  ) : (
                    <div className="p-2.5">
                      <button
                        type="button"
                        disabled={locked}
                        onClick={() => { resetAction(); onSelectConversation(conv.id) }}
                        className="block w-full text-left focus:outline-none"
                      >
                        <div className="truncate text-xs font-medium text-primary">
                          {conv.title}
                        </div>
                        <div className="mt-1 flex items-center justify-between gap-2 font-mono text-[10px] text-secondary">
                          <span>
                            {conv.message_count}{' '}
                            {conv.message_count === 1 ? 'msg' : 'msgs'}
                          </span>
                          <span className="truncate">
                            {formatDateTime(conv.updated_at)}
                          </span>
                        </div>
                      </button>

                      <div className="mt-2 flex items-center justify-end gap-1.5">
                        {isConfirmingDelete ? (
                          <>
                            <span className="mr-auto font-mono text-[10px] text-loss">
                              Delete?
                            </span>
                            <button
                              type="button"
                              disabled={locked}
                              onClick={resetAction}
                              className="border border-hairline bg-surface px-1.5 py-0.5 font-mono text-[10px] text-secondary hover:text-primary disabled:opacity-60"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              disabled={locked}
                              onClick={() => {
                                void onDeleteConversation(conv.id).then((ok) => {
                                  if (ok) setConfirmDeleteId(null)
                                })
                              }}
                              className="border border-loss/50 bg-loss/15 px-1.5 py-0.5 font-mono text-[10px] text-loss hover:bg-loss/25 disabled:opacity-60"
                            >
                              {isBusy ? 'Deleting...' : 'Confirm'}
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              disabled={locked}
                              onClick={() => startEditing(conv)}
                              className="border border-hairline bg-surface px-1.5 py-0.5 font-mono text-[10px] text-secondary transition-colors hover:border-accent/40 hover:text-primary disabled:opacity-60"
                            >
                              Rename
                            </button>
                            <button
                              type="button"
                              disabled={locked}
                              onClick={() => {
                                resetAction()
                                setConfirmDeleteId(conv.id)
                              }}
                              className="border border-hairline bg-surface px-1.5 py-0.5 font-mono text-[10px] text-secondary transition-colors hover:border-loss/40 hover:text-loss disabled:opacity-60"
                            >
                              Delete
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </aside>
  )
}
