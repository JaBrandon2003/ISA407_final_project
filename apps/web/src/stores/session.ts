import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import type { Session } from '../types'
import { apiError } from '../api/client'
import {
  archiveSession,
  createSession,
  deleteSession,
  forkSession,
  getSession,
  listSessions,
  renameSession,
} from '../api/sessions'
import { useUiStore } from './ui'

export const useSessionStore = defineStore('session', () => {
  const items = ref<Session[]>([])
  const currentId = ref('')
  const nextCursor = ref<string | null>(null)
  const loading = ref(false)
  const loadingMore = ref(false)
  const creating = ref(false)
  const query = ref('')
  const error = ref('')

  const current = computed(() => items.value.find((item) => item.id === currentId.value) ?? null)
  const hasMore = computed(() => Boolean(nextCursor.value))

  function notifyError(err: unknown): void {
    error.value = apiError(err)
    useUiStore().notify(error.value, 'error')
  }

  /** 首次加载 / 搜索时重置列表。 */
  async function load(): Promise<void> {
    loading.value = true
    error.value = ''
    try {
      const page = await listSessions({ q: query.value.trim() || undefined })
      items.value = page.items
      nextCursor.value = page.next_cursor
      if (!currentId.value || !items.value.some((item) => item.id === currentId.value)) {
        currentId.value = items.value[0]?.id ?? ''
      }
    } catch (err) {
      notifyError(err)
    } finally {
      loading.value = false
    }
  }

  async function loadMore(): Promise<void> {
    if (!nextCursor.value || loadingMore.value) return
    loadingMore.value = true
    try {
      const page = await listSessions({
        cursor: nextCursor.value,
        q: query.value.trim() || undefined,
      })
      const known = new Set(items.value.map((item) => item.id))
      items.value = [...items.value, ...page.items.filter((item) => !known.has(item.id))]
      nextCursor.value = page.next_cursor
    } catch (err) {
      notifyError(err)
    } finally {
      loadingMore.value = false
    }
  }

  async function search(keyword: string): Promise<void> {
    query.value = keyword
    await load()
  }

  async function create(title?: string): Promise<Session | null> {
    creating.value = true
    try {
      const session = await createSession(title)
      items.value = [session, ...items.value.filter((item) => item.id !== session.id)]
      currentId.value = session.id
      return session
    } catch (err) {
      notifyError(err)
      return null
    } finally {
      creating.value = false
    }
  }

  /** 乐观重命名，失败回滚。 */
  async function rename(id: string, title: string): Promise<void> {
    const target = items.value.find((item) => item.id === id)
    const next = title.trim()
    if (!target || !next || next === target.title) return
    const previous = target.title
    target.title = next
    try {
      const updated = await renameSession(id, next)
      Object.assign(target, updated)
    } catch (err) {
      target.title = previous
      notifyError(err)
    }
  }

  async function remove(id: string): Promise<void> {
    const index = items.value.findIndex((item) => item.id === id)
    try {
      await deleteSession(id)
    } catch (err) {
      notifyError(err)
      return
    }
    const rest = items.value.filter((item) => item.id !== id)
    items.value = rest
    if (currentId.value === id) {
      currentId.value = rest[Math.min(index, rest.length - 1)]?.id ?? ''
    }
  }

  async function archive(id: string): Promise<void> {
    try {
      await archiveSession(id)
    } catch (err) {
      notifyError(err)
      return
    }
    const rest = items.value.filter((item) => item.id !== id)
    items.value = rest
    if (currentId.value === id) currentId.value = rest[0]?.id ?? ''
  }

  async function fork(id: string): Promise<Session | null> {
    try {
      const copy = await forkSession(id)
      items.value = [copy, ...items.value]
      currentId.value = copy.id
      return copy
    } catch (err) {
      notifyError(err)
      return null
    }
  }

  /** 刷新单个会话（例如首轮回答后回填标题）。 */
  async function refreshOne(id: string): Promise<void> {
    if (!id) return
    try {
      const fresh = await getSession(id)
      const target = items.value.find((item) => item.id === id)
      if (target) Object.assign(target, fresh)
      else items.value = [fresh, ...items.value]
    } catch {
      // 刷新失败不打断主流程
    }
  }

  function select(id: string): void {
    currentId.value = id
    useUiStore().toggleSidebar(false)
  }

  return {
    items,
    currentId,
    nextCursor,
    loading,
    loadingMore,
    creating,
    query,
    error,
    current,
    hasMore,
    load,
    loadMore,
    search,
    create,
    rename,
    remove,
    archive,
    fork,
    refreshOne,
    select,
  }
})
