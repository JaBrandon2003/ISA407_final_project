import { authHeaders, API_BASE } from '../api/client'

export interface ParsedFrame {
  event: string
  data: unknown
}

/** 解析单个 SSE 帧（不含分隔空行），兼容多行 data 与注释行。 */
export function parseSSEFrame(raw: string): ParsedFrame | null {
  let event = 'message'
  const dataLines: string[] = []

  for (const line of raw.split(/\r?\n/)) {
    if (!line || line.startsWith(':')) continue
    const index = line.indexOf(':')
    const field = index === -1 ? line : line.slice(0, index)
    let value = index === -1 ? '' : line.slice(index + 1)
    if (value.startsWith(' ')) value = value.slice(1)

    if (field === 'event') event = value
    else if (field === 'data') dataLines.push(value)
  }

  if (!dataLines.length) return null
  const text = dataLines.join('\n')
  let data: unknown = text
  try {
    data = JSON.parse(text)
  } catch {
    // 非 JSON 的 data 原样返回
  }
  return { event, data }
}

export type SSEHandler = (event: string, data: any) => void

/** 用 fetch + ReadableStream 消费 SSE（EventSource 不支持 POST body / Header）。 */
export async function streamSSE(
  path: string,
  body: unknown,
  handler: SSEHandler,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...authHeaders() },
    body: JSON.stringify(body ?? {}),
    signal,
  })

  if (!response.ok) {
    let message = `HTTP ${response.status}`
    try {
      const payload = await response.json()
      message = payload.detail || message
    } catch {
      // 忽略非 JSON 错误体
    }
    throw new Error(message)
  }
  if (!response.body) throw new Error('当前浏览器不支持流式响应')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  const flushFrame = () => {
    const frame = parseSSEFrame(buffer)
    buffer = ''
    if (frame) handler(frame.event, frame.data)
  }

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let match = /\r?\n\r?\n/.exec(buffer)
    while (match) {
      const raw = buffer.slice(0, match.index)
      buffer = buffer.slice(match.index + match[0].length)
      const frame = parseSSEFrame(raw)
      if (frame) handler(frame.event, frame.data)
      match = /\r?\n\r?\n/.exec(buffer)
    }
  }

  buffer += decoder.decode()
  if (buffer.trim()) flushFrame()
}
