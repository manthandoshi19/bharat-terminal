import type {
  AssistantChatRequest,
  AssistantChatResponse,
  ConversationCreateRequest,
  ConversationDetailResponse,
  ConversationSummary,
  ConversationUpdateRequest,
} from '../types/assistant'
import api from './api'

const ASSISTANT_CHAT_TIMEOUT_MS = 60000

export async function listConversations(): Promise<ConversationSummary[]> {
  const { data } = await api.get<ConversationSummary[]>(
    '/api/assistant/conversations',
  )
  return data
}

export async function createConversation(
  payload: ConversationCreateRequest,
): Promise<ConversationSummary> {
  const { data } = await api.post<ConversationSummary>(
    '/api/assistant/conversations',
    payload,
  )
  return data
}

export async function getConversation(
  conversationId: number,
): Promise<ConversationDetailResponse> {
  const { data } = await api.get<ConversationDetailResponse>(
    `/api/assistant/conversations/${conversationId}`,
  )
  return data
}

export async function renameConversation(
  conversationId: number,
  payload: ConversationUpdateRequest,
): Promise<ConversationSummary> {
  const { data } = await api.patch<ConversationSummary>(
    `/api/assistant/conversations/${conversationId}`,
    payload,
  )
  return data
}

export async function deleteConversation(conversationId: number): Promise<void> {
  await api.delete(`/api/assistant/conversations/${conversationId}`)
}

export async function sendAssistantChat(
  payload: AssistantChatRequest,
): Promise<AssistantChatResponse> {
  const { data } = await api.post<AssistantChatResponse>(
    '/api/assistant/chat',
    payload,
    { timeout: ASSISTANT_CHAT_TIMEOUT_MS },
  )
  return data
}
