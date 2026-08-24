import { apiRequest } from '@/api/client'
import type { ChatAdapter, ChatRequest, ChatResponse } from '@/types/api'

export const realChatAdapter: ChatAdapter = {
  chat(request: ChatRequest): Promise<ChatResponse> {
    return apiRequest('/api/chat', {
      method: 'POST',
      body: JSON.stringify(request),
    })
  },
}
