import { http } from './client'
import type { Message } from '../types'

export interface MessagePage {
  items: Message[]
  next_cursor: string | null
}

export async function listMessages(
  sessionId: string,
  params: { cursor?: string | null; limit?: number } = {},
): Promise<MessagePage> {
  const { data } = await http.get<MessagePage>(`/sessions/${sessionId}/messages`, {
    params: { cursor: params.cursor || undefined, limit: params.limit ?? 50 },
  })
  return data
}

export async function deleteMessage(messageId: string): Promise<void> {
  await http.delete(`/messages/${messageId}`)
}

export async function messagePlain(messageId: string): Promise<string> {
  const { data } = await http.get<string>(`/messages/${messageId}/plain`, {
    responseType: 'text',
  })
  return data
}
