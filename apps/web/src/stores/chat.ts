import { computed, reactive, ref } from 'vue'
import { defineStore } from 'pinia'
import type { Message } from '../types'
import { apiError } from '../api/client'
import { deleteMessage as apiDeleteMessage, listMessages, messagePlain } from '../api/messages'
import { stopSession } from '../api/sessions'
import { streamSSE } from '../composables/useSSE'
import { useSessionStore } from './session'
import { useUiStore } from './ui'

const TOOL_HINTS: Record<string, string> = {
  search_articles: '检索需要一些时间，请稍候…',
  get_article: '正在读取文章全文…',
  list_articles: '正在浏览文章列表…',
  list_accounts: '正在查询公众号列表…',
  get_knowledge_snapshot: '正在获取知识库快照…',
  get_current_time: '正在确认当前时间…',
}

function blankMessage(role: Message['role'], content: string, seq: number): Message {
  return {
    id: `local-${role}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    role,
    content,
    status: role === 'assistant' ? 'streaming' : 'done',
    seq,
    attachments: [],
    citations: [],
    tool_trace: [],
    token_usage: {},
    local: true,
  }
}

export const useChatStore = defineStore('chat', () => {
  const bySession = reactive<Record<string, Message[]>>({})
  const cursors = reactive<Record<string, string | null>>({})
  const loading = reactive<Record<string, boolean>>({})
  const streaming = ref('')
  const hint = ref('')
  const snapshotDate = ref('')
  const error = ref('')

  let controller: AbortController | null = null
  let stopRequested = false

  /** 进度平滑：后端步进较粗，用定时器让百分比连续爬升。 */
  let smoothTimer: ReturnType<typeof setInterval> | null = null
  let smoothMessage: Message | null = null
  let smoothTarget = 0
  let smoothLastEvent = 0
  let creepAt = 0

  function stopSmoothing(): void {
    if (smoothTimer !== null) {
      clearInterval(smoothTimer)
      smoothTimer = null
    }
    smoothMessage = null
    smoothTarget = 0
    smoothLastEvent = 0
    creepAt = 0
  }

  /**
   * 进度平滑：
   * - 有新的后端进度时快速逼近目标值；
   * - 目标值长时间不动（如 RAG 检索 10–30 秒）时缓慢“爬升”，
   *   最多爬到目标 +12%，避免进度条看起来卡死。
   */
  function startSmoothing(message: Message): void {
    stopSmoothing()
    smoothMessage = message
    smoothTarget = message.progress?.percent ?? 0
    smoothLastEvent = Date.now()
    creepAt = smoothLastEvent
    smoothTimer = setInterval(() => {
      const progress = smoothMessage?.progress
      if (!progress) return
      if (progress.percent < smoothTarget) {
        const step = Math.max(1, Math.ceil((smoothTarget - progress.percent) / 4))
        progress.percent = Math.min(smoothTarget, progress.percent + step)
        return
      }
      const now = Date.now()
      if (now - smoothLastEvent < 1200 || progress.percent >= Math.min(smoothTarget + 12, 94)) {
        return
      }
      if (now - creepAt >= 1200) {
        creepAt = now
        progress.percent += 1
      }
    }, 350)
  }

  function applyProgress(message: Message, data: any): void {
    const percent = Math.min(100, Math.max(0, Number(data?.percent ?? 0)))
    if (!message.progress) {
      message.progress = { step: 'working', label: '正在处理…', percent: 0 }
    }
    if (data?.step) message.progress.step = String(data.step)
    if (data?.label) message.progress.label = String(data.label)
    if (data?.detail) message.progress.detail = data.detail
    smoothMessage = message
    smoothLastEvent = Date.now()
    creepAt = smoothLastEvent
    // 爬升可能已越过真实进度，目标值不能低于当前显示值，否则会倒退/停住
    smoothTarget = Math.max(smoothTarget, percent, message.progress.percent)
  }

  const busy = computed(() => Boolean(streaming.value))

  function messagesOf(sessionId: string): Message[] {
    let list = bySession[sessionId]
    if (!list) {
      list = []
      bySession[sessionId] = list
    }
    return list
  }

  async function loadLatest(sessionId: string): Promise<void> {
    if (!sessionId) return
    loading[sessionId] = true
    try {
      const page = await listMessages(sessionId, { limit: 30 })
      bySession[sessionId] = page.items
      cursors[sessionId] = page.next_cursor
    } catch (err) {
      error.value = apiError(err)
    } finally {
      loading[sessionId] = false
    }
  }

  async function loadOlder(sessionId: string): Promise<void> {
    const cursor = cursors[sessionId]
    if (!cursor) return
    loading[sessionId] = true
    try {
      const page = await listMessages(sessionId, { cursor, limit: 30 })
      const existing = messagesOf(sessionId)
      const known = new Set(existing.map((item) => item.id))
      bySession[sessionId] = [...page.items.filter((item) => !known.has(item.id)), ...existing]
      cursors[sessionId] = page.next_cursor
    } catch (err) {
      error.value = apiError(err)
    } finally {
      loading[sessionId] = false
    }
  }

  async function ensure(sessionId: string): Promise<void> {
    if (!sessionId || bySession[sessionId]) return
    await loadLatest(sessionId)
  }

  function applyEvent(assistant: Message, event: string, data: any): void {
    switch (event) {
      case 'meta':
        assistant.id = data?.message_id || assistant.id
        break
      case 'token':
        assistant.content += data?.delta || ''
        break
      case 'progress':
        applyProgress(assistant, data)
        break
      case 'tool':
        if (data?.status === 'start') {
          hint.value = TOOL_HINTS[data.name] || `正在调用 ${data.name}…`
        } else {
          hint.value = ''
          assistant.tool_trace.push({ name: data?.name, ok: Boolean(data?.ok) })
        }
        break
      case 'sources':
        assistant.citations = data?.items || []
        snapshotDate.value = data?.snapshot_date || ''
        break
      case 'usage':
        assistant.token_usage = data || {}
        break
      case 'done':
        if (assistant.progress) smoothTarget = 100
        assistant.status = 'done'
        break
      case 'error':
        assistant.status = 'failed'
        assistant.error = data?.message || '生成失败，请稍后重试'
        error.value = assistant.error || '生成失败'
        break
      default:
        break
    }
  }

  async function syncAfterStream(sessionId: string): Promise<void> {
    await loadLatest(sessionId)
    await useSessionStore().refreshOne(sessionId)
  }

  async function send(sessionId: string, content: string, attachments: string[] = []): Promise<void> {
    if (!sessionId || streaming.value) return
    error.value = ''
    stopRequested = false

    const list = messagesOf(sessionId)
    const lastSeq = list.length ? list[list.length - 1]?.seq ?? 0 : 0
    const userMessage = blankMessage('user', content, lastSeq + 1)
    userMessage.attachments = attachments
    list.push(userMessage, blankMessage('assistant', '', lastSeq + 2))
    // 取回数组中的响应式代理，后续原地更新才能触发视图重渲染
    const assistant = list[list.length - 1] as Message
    assistant.progress = { step: 'guard', label: '正在理解你的问题…', percent: 0 }

    streaming.value = sessionId
    hint.value = ''
    controller = new AbortController()
    startSmoothing(assistant)

    try {
      await streamSSE(
        `/sessions/${sessionId}/messages`,
        { content, stream: true, attachments },
        (event, data) => applyEvent(assistant, event, data),
        controller.signal,
      )
      if (assistant.status === 'streaming') assistant.status = 'done'
    } catch (err) {
      if (stopRequested || (err instanceof DOMException && err.name === 'AbortError')) {
        assistant.status = 'cancelled'
      } else {
        assistant.status = 'failed'
        assistant.error = apiError(err)
        error.value = assistant.error
      }
    } finally {
      stopSmoothing()
      assistant.progress = undefined
      streaming.value = ''
      hint.value = ''
      controller = null
      await syncAfterStream(sessionId)
    }
  }

  async function stop(sessionId: string): Promise<void> {
    if (!sessionId || streaming.value !== sessionId) return
    stopRequested = true
    try {
      await stopSession(sessionId)
    } catch {
      // 停止请求失败时仍断开本地连接
    }
    controller?.abort()
  }

  /** 重新生成：隐藏旧回答，流式产出新回答；成功后删除旧消息避免重复。 */
  async function regenerate(sessionId: string, messageId: string): Promise<void> {
    if (streaming.value || !sessionId) return
    const list = messagesOf(sessionId)
    const index = list.findIndex((item) => item.id === messageId)
    if (index === -1) return

    const previous = list[index]
    if (!previous) return
    list.splice(index, 1, blankMessage('assistant', '', previous.seq))
    // 同上：使用响应式代理做后续原地更新
    const replacement = list[index] as Message
    replacement.progress = { step: 'guard', label: '正在理解你的问题…', percent: 0 }

    error.value = ''
    stopRequested = false
    streaming.value = sessionId
    hint.value = ''
    controller = new AbortController()
    startSmoothing(replacement)

    try {
      await streamSSE(
        `/messages/${messageId}:regenerate`,
        {},
        (event, data) => applyEvent(replacement, event, data),
        controller.signal,
      )
      if (replacement.status === 'streaming') replacement.status = 'done'
    } catch (err) {
      if (stopRequested || (err instanceof DOMException && err.name === 'AbortError')) {
        replacement.status = 'cancelled'
      } else {
        replacement.status = 'failed'
        replacement.error = apiError(err)
        error.value = replacement.error
      }
    } finally {
      stopSmoothing()
      replacement.progress = undefined
      streaming.value = ''
      hint.value = ''
      controller = null
      if (replacement.status === 'done') {
        try {
          await apiDeleteMessage(messageId)
        } catch {
          // 旧回答删除失败不影响新回答展示
        }
      }
      await syncAfterStream(sessionId)
    }
  }

  async function retry(sessionId: string, message: Message): Promise<void> {
    if (message.id && !message.id.startsWith('local-')) {
      await regenerate(sessionId, message.id)
      return
    }
    await loadLatest(sessionId)
  }

  async function removeMessage(sessionId: string, messageId: string): Promise<void> {
    const isLocal = messageId.startsWith('local-')
    if (!isLocal) {
      try {
        await apiDeleteMessage(messageId)
      } catch (err) {
        useUiStore().notify(apiError(err), 'error')
        return
      }
    }
    bySession[sessionId] = messagesOf(sessionId).filter((item) => item.id !== messageId)
    await useSessionStore().refreshOne(sessionId)
  }

  /** 复制用纯文本：优先已渲染 Markdown 的纯文本，失败降级后端 /plain。 */
  async function plainText(message: Message, renderedText: string): Promise<string> {
    if (renderedText.trim()) return renderedText
    if (message.id && !message.id.startsWith('local-')) {
      try {
        return await messagePlain(message.id)
      } catch {
        return message.content
      }
    }
    return message.content
  }

  function forget(sessionId: string): void {
    delete bySession[sessionId]
    delete cursors[sessionId]
    delete loading[sessionId]
  }

  return {
    bySession,
    cursors,
    loading,
    streaming,
    hint,
    snapshotDate,
    error,
    busy,
    messagesOf,
    loadLatest,
    loadOlder,
    ensure,
    send,
    stop,
    regenerate,
    retry,
    removeMessage,
    plainText,
    forget,
  }
})
