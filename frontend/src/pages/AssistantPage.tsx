import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ChatPanel } from '../components/assistant/ChatPanel'
import { ConversationSidebar } from '../components/assistant/ConversationSidebar'
import { PageHeader } from '../components/PageHeader'
import { SimulatedDataBadge } from '../components/SimulatedDataBadge'
import {
  createConversation,
  deleteConversation,
  getConversation,
  listConversations,
  renameConversation,
  sendAssistantChat,
} from '../services/assistantService'
import type {
  AIMessageResponse,
  ConversationSummary,
} from '../types/assistant'
import { normalizeApiError } from '../utils/errors'

export default function AssistantPage() {
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [listLoading, setListLoading] = useState(true)
  const [listError, setListError] = useState<string | null>(null)
  const [sidebarActionError, setSidebarActionError] = useState<string | null>(
    null,
  )
  const [busyConversationId, setBusyConversationId] = useState<number | null>(
    null,
  )
  const [isCreating, setIsCreating] = useState(false)

  const [selectedConversationId, setSelectedConversationId] = useState<
    number | null
  >(null)
  const [messages, setMessages] = useState<AIMessageResponse[]>([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState<string | null>(null)

  const [isSending, setIsSending] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)
  const [failedMessage, setFailedMessage] = useState<string | null>(null)
  const [activeModel, setActiveModel] = useState<string | null>(null)
  const [showMobileSidebar, setShowMobileSidebar] = useState(false)

  const historyRequestSeq = useRef(0)
  const sendingLockRef = useRef(false)
  const mutationLockRef = useRef(false)
  const listRequestSeq = useRef(0)
  const listPendingRef = useRef(false)
  const listRefreshNeededRef = useRef(false)

  const loadConversations = useCallback(async () => {
    if (sendingLockRef.current || mutationLockRef.current) return
    const seq = ++listRequestSeq.current
    listPendingRef.current = true
    setListLoading(true)
    setListError(null)
    try {
      const items = await listConversations()
      if (listRequestSeq.current === seq) setConversations(items)
    } catch (err) {
      if (listRequestSeq.current === seq) setListError(normalizeApiError(err).message)
    } finally {
      if (listRequestSeq.current === seq) {
        listPendingRef.current = false
        setListLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    let active = true
    const seq = ++listRequestSeq.current
    listPendingRef.current = true
    listConversations()
      .then((items) => {
        if (active && listRequestSeq.current === seq) {
          setConversations(items)
          setListError(null)
        }
      })
      .catch((err) => {
        if (active && listRequestSeq.current === seq) {
          setListError(normalizeApiError(err).message)
        }
      })
      .finally(() => {
        if (active && listRequestSeq.current === seq) {
          listPendingRef.current = false
          setListLoading(false)
        }
      })
    return () => {
      active = false
    }
  }, [])

  const invalidatePendingList = useCallback(() => {
    if (listPendingRef.current) {
      listRefreshNeededRef.current = true
      listPendingRef.current = false
      listRequestSeq.current += 1
      setListLoading(false)
    }
  }, [])

  const refreshInvalidatedList = useCallback(() => {
    if (listRefreshNeededRef.current) {
      listRefreshNeededRef.current = false
      void loadConversations()
    }
  }, [loadConversations])

  const loadConversationHistory = useCallback(async (conversationId: number) => {
    if (sendingLockRef.current || mutationLockRef.current) return
    const seq = ++historyRequestSeq.current
    setHistoryLoading(true)
    setHistoryError(null)
    setSendError(null)
    setFailedMessage(null)
    try {
      const detail = await getConversation(conversationId)
      if (historyRequestSeq.current !== seq) {
        return
      }
      setMessages(detail.messages)
    } catch (err) {
      if (historyRequestSeq.current !== seq) {
        return
      }
      setHistoryError(normalizeApiError(err).message)
    } finally {
      if (historyRequestSeq.current === seq) {
        setHistoryLoading(false)
      }
    }
  }, [])

  const handleSelectConversation = useCallback(
    (conversationId: number) => {
      if (sendingLockRef.current || mutationLockRef.current) {
        return
      }
      setSelectedConversationId(conversationId)
      setActiveModel(null)
      setMessages([])
      setShowMobileSidebar(false)
      void loadConversationHistory(conversationId)
    },
    [loadConversationHistory],
  )

  const handleStartNewChat = useCallback(() => {
    if (sendingLockRef.current || mutationLockRef.current) {
      return
    }
    historyRequestSeq.current += 1
    setSelectedConversationId(null)
    setActiveModel(null)
    setMessages([])
    setHistoryLoading(false)
    setHistoryError(null)
    setSendError(null)
    setFailedMessage(null)
    setShowMobileSidebar(false)
  }, [])

  const handleCreateConversation = useCallback(
    async (title: string): Promise<boolean> => {
      if (sendingLockRef.current || mutationLockRef.current) return false
      mutationLockRef.current = true
      invalidatePendingList()
      setIsCreating(true)
      setSidebarActionError(null)
      try {
        const created = await createConversation({ title })
        setConversations((prev) => [created, ...prev.filter((item) => item.id !== created.id)])
        historyRequestSeq.current += 1
        setSelectedConversationId(created.id)
        setActiveModel(null)
        setMessages([])
        setHistoryLoading(false)
        setHistoryError(null)
        setSendError(null)
        setFailedMessage(null)
        setShowMobileSidebar(false)
        return true
      } catch (err) {
        setSidebarActionError(normalizeApiError(err).message)
        return false
      } finally {
        mutationLockRef.current = false
        setIsCreating(false)
        refreshInvalidatedList()
      }
    },
    [invalidatePendingList, refreshInvalidatedList],
  )

  const handleRenameConversation = useCallback(
    async (conversationId: number, title: string): Promise<boolean> => {
      if (sendingLockRef.current || mutationLockRef.current) return false
      mutationLockRef.current = true
      invalidatePendingList()
      setBusyConversationId(conversationId)
      setSidebarActionError(null)
      try {
        const updated = await renameConversation(conversationId, { title })
        setConversations((prev) =>
          prev.map((item) => (item.id === conversationId ? updated : item)),
        )
        return true
      } catch (err) {
        setSidebarActionError(normalizeApiError(err).message)
        return false
      } finally {
        mutationLockRef.current = false
        setBusyConversationId(null)
        refreshInvalidatedList()
      }
    },
    [invalidatePendingList, refreshInvalidatedList],
  )

  const handleDeleteConversation = useCallback(
    async (conversationId: number): Promise<boolean> => {
      if (sendingLockRef.current || mutationLockRef.current) return false
      mutationLockRef.current = true
      invalidatePendingList()
      setBusyConversationId(conversationId)
      setSidebarActionError(null)
      try {
        await deleteConversation(conversationId)
        setConversations((prev) =>
          prev.filter((item) => item.id !== conversationId),
        )
        if (selectedConversationId === conversationId) {
          historyRequestSeq.current += 1
          setSelectedConversationId(null)
          setActiveModel(null)
          setMessages([])
          setHistoryLoading(false)
          setHistoryError(null)
          setSendError(null)
          setFailedMessage(null)
        }
        return true
      } catch (err) {
        setSidebarActionError(normalizeApiError(err).message)
        return false
      } finally {
        mutationLockRef.current = false
        setBusyConversationId(null)
        refreshInvalidatedList()
      }
    },
    [selectedConversationId, invalidatePendingList, refreshInvalidatedList],
  )

  const handleSendMessage = useCallback(
    async (messageText: string): Promise<boolean> => {
      if (sendingLockRef.current || mutationLockRef.current || historyLoading || historyError) {
        return false
      }
      sendingLockRef.current = true
      historyRequestSeq.current += 1
      invalidatePendingList()
      setHistoryLoading(false)
      setIsSending(true)
      setSendError(null)
      setFailedMessage(null)

      const targetConversationId = selectedConversationId
      try {
        const response = await sendAssistantChat({
          message: messageText,
          conversation_id: targetConversationId,
        })

        setActiveModel(response.model)
        setSelectedConversationId(response.conversation_id)
        setMessages((prev) => [
          ...prev,
          response.user_message,
          response.assistant_message,
        ])

        setConversations((prev) => {
          const existing = prev.find(
            (item) => item.id === response.conversation_id,
          )
          const updatedSummary: ConversationSummary = {
            id: response.conversation_id,
            title: existing?.title ?? response.title,
            message_count: existing ? existing.message_count + 2 : 2,
            created_at:
              existing?.created_at ?? response.user_message.created_at,
            updated_at: response.assistant_message.created_at,
          }
          const others = prev.filter(
            (item) => item.id !== response.conversation_id,
          )
          return [updatedSummary, ...others]
        })

        return true
      } catch (err) {
        setSendError(normalizeApiError(err).message)
        setFailedMessage(messageText)
        return false
      } finally {
        sendingLockRef.current = false
        setIsSending(false)
        refreshInvalidatedList()
      }
    },
    [selectedConversationId, historyLoading, historyError, invalidatePendingList, refreshInvalidatedList],
  )

  const handleRetrySend = useCallback(async (): Promise<boolean> => {
    if (!failedMessage || sendingLockRef.current) {
      return false
    }
    return handleSendMessage(failedMessage)
  }, [failedMessage, handleSendMessage])

  const selectedConversation = useMemo(
    () =>
      conversations.find((item) => item.id === selectedConversationId) ?? null,
    [conversations, selectedConversationId],
  )

  return (
    <div className="flex h-full flex-col gap-3">
      <PageHeader
        title="AI Research Assistant"
        subtitle="Grounded equity research synthesis over simulated NSE/BSE terminal records."
        meta={<SimulatedDataBadge />}
        actions={
          <button
            type="button"
            onClick={() => setShowMobileSidebar((prev) => !prev)}
            className="border border-hairline bg-elevated px-2.5 py-1 font-mono text-[11px] text-primary hover:border-accent/50 lg:hidden"
          >
            {showMobileSidebar ? 'Hide Conversations' : 'Conversations'}
          </button>
        }
      />

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 lg:grid-cols-[280px_minmax(0,1fr)]">
        <div
          className={`${
            showMobileSidebar ? 'block' : 'hidden'
          } max-h-80 lg:block lg:max-h-[calc(100vh-11rem)]`}
        >
          <ConversationSidebar
            conversations={conversations}
            selectedId={selectedConversationId}
            isLoading={listLoading}
            error={listError}
            actionError={sidebarActionError}
            busyConversationId={busyConversationId}
            isCreating={isCreating}
            locked={isSending || isCreating || busyConversationId !== null}
            onRetry={() => void loadConversations()}
            onDismissActionError={() => setSidebarActionError(null)}
            onSelectConversation={handleSelectConversation}
            onStartNewChat={handleStartNewChat}
            onCreateConversation={handleCreateConversation}
            onRenameConversation={handleRenameConversation}
            onDeleteConversation={handleDeleteConversation}
          />
        </div>

        <div className="min-h-0 lg:h-[calc(100vh-11rem)]">
          <ChatPanel
            conversationTitle={selectedConversation?.title ?? null}
            messages={messages}
            isLoadingHistory={historyLoading}
            historyError={historyError}
            isSending={isSending}
            mutationBusy={isCreating || busyConversationId !== null}
            sendError={sendError}
            failedMessage={failedMessage}
            activeModel={activeModel}
            onRetryLoadHistory={() => {
              if (selectedConversationId !== null) {
                void loadConversationHistory(selectedConversationId)
              }
            }}
            onSendMessage={handleSendMessage}
            onRetrySend={handleRetrySend}
            onDismissSendError={() => {
              setSendError(null)
              setFailedMessage(null)
            }}
          />
        </div>
      </div>
    </div>
  )
}
