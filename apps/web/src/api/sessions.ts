import { http } from './client'
import type { Session } from '../types'

export interface SessionPage {
  items: Session[]
  next_cursor: string | null
}

export async function listSessions(params: {
  cursor?: string | null
  limit?: number
  q?: string
}): Promise<SessionPage> {
  const { data } = await http.get<SessionPage>('/sessions', {
    params: { cursor: params.cursor || undefined, limit: params.limit ?? 20, q: params.q || undefined },
  })
  return data
}

export async function getSession(id: string): Promise<Session> {
  const { data } = await http.get<Session>(`/sessions/${id}`)
  return data
}

export async function createSession(title?: string): Promise<Session> {
  const { data } = await http.post<Session>('/sessions', { title: title || null })
  return data
}

export async function renameSession(id: string, title: string): Promise<Session> {
  const { data } = await http.patch<Session>(`/sessions/${id}`, { title })
  return data
}

export async function deleteSession(id: string): Promise<void> {
  await http.delete(`/sessions/${id}`)
}

export async function archiveSession(id: string): Promise<Session> {
  const { data } = await http.post<Session>(`/sessions/${id}:archive`)
  return data
}

export async function forkSession(id: string): Promise<Session> {
  const { data } = await http.post<Session>(`/sessions/${id}:fork`)
  return data
}

export async function stopSession(id: string): Promise<boolean> {
  const { data } = await http.post<{ stopped: boolean }>(`/sessions/${id}:stop`)
  return data.stopped
}

export async function downloadExport(id: string, format: 'md' | 'json'): Promise<void> {
  const response = await http.get(`/sessions/${id}/export`, {
    params: { format },
    responseType: 'blob',
  })
  const url = URL.createObjectURL(response.data as Blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `session-${id}.${format}`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}
