export type MessageRole = 'user' | 'assistant'

export interface ConversationSummary {
  id: number
  title: string
  message_count: number
  created_at: string
  updated_at: string
}

export interface ConversationCreateRequest {
  title: string
}

export interface ConversationUpdateRequest {
  title: string
}

export interface AIMessageResponse {
  id: number
  conversation_id: number
  role: MessageRole
  content: string
  created_at: string
}

export interface ConversationDetailResponse {
  id: number
  title: string
  created_at: string
  updated_at: string
  messages: AIMessageResponse[]
}

export interface AssistantChatRequest {
  message: string
  conversation_id?: number | null
}

export interface AssistantChatResponse {
  conversation_id: number
  title: string
  user_message: AIMessageResponse
  assistant_message: AIMessageResponse
  model: string
  is_simulated: boolean
}
