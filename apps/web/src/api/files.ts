import { http } from './client'
import type { Attachment } from '../types'

export async function uploadImage(file: File): Promise<Attachment> {
  const form = new FormData()
  form.append('file', file)
  form.append('kind', 'image')
  const { data } = await http.post<{
    id: string
    name: string
    url: string
    size: number
  }>('/files', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120_000,
  })
  return { id: data.id, name: data.name, size: data.size, url: data.url }
}
