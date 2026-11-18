<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { onClickOutside } from '@vueuse/core'
import SessionList from '../components/SessionSidebar/SessionList.vue'
import MessageList from '../components/ChatArea/MessageList.vue'
import ChatInput from '../components/Composer/ChatInput.vue'
import ExportDialog from '../components/ExportDialog.vue'
import { useSessionStore } from '../stores/session'
import { useChatStore } from '../stores/chat'
import { useUiStore } from '../stores/ui'
import { useAuthStore } from '../stores/auth'

const sessions = useSessionStore()
const chat = useChatStore()
const ui = useUiStore()
const auth = useAuthStore()

const exportOpen = ref(false)
const menuOpen = ref(false)
const menuRef = ref<HTMLElement | null>(null)

onClickOutside(menuRef, () => {
  menuOpen.value = false
})

const currentTitle = computed(() => sessions.current?.title || '新会话')
const busy = computed(() => chat.streaming === sessions.currentId)
const snapshot = computed(() => chat.snapshotDate)

onMounted(async () => {
  await sessions.load()
  if (sessions.currentId) await chat.ensure(sessions.currentId)
})

watch(
  () => sessions.currentId,
  async (id) => {
    if (id) await chat.ensure(id)
  },
)

async function handleSend(text: string, attachments: string[] = []): Promise<void> {
  let sessionId = sessions.currentId
  if (!sessionId) {
    const session = await sessions.create()
    if (!session) return
    sessionId = session.id
  }
  await chat.send(sessionId, text, attachments)
}

async function handleStop(): Promise<void> {
  await chat.stop(sessions.currentId)
}

async function handleDelete(): Promise<void> {
  menuOpen.value = false
  const id = sessions.currentId
  if (!id) return
  const ok = await ui.confirm({
    title: '删除会话',
    message: '删除后该会话的消息、附件与检索记录都会被清理，且无法恢复。',
    confirmText: '删除',
    danger: true,
  })
  if (!ok) return
  await sessions.remove(id)
  chat.forget(id)
  ui.notify('会话已删除', 'success')
}

async function handleArchive(): Promise<void> {
  menuOpen.value = false
  const id = sessions.currentId
  if (!id) return
  await sessions.archive(id)
  ui.notify('会话已归档', 'success')
}

async function handleFork(): Promise<void> {
  menuOpen.value = false
  const id = sessions.currentId
  if (!id) return
  const copy = await sessions.fork(id)
  if (copy) ui.notify('已复制为新会话', 'success')
}
</script>

<template>
  <div class="app-shell">
    <div
      v-if="ui.sidebarOpen"
      class="sidebar-overlay"
      @click="ui.toggleSidebar(false)"
    />

    <aside class="sidebar" :class="{ open: ui.sidebarOpen }">
      <SessionList />
    </aside>

    <main class="chat-main">
      <header class="chat-header">
        <button
          type="button"
          class="icon-btn menu-btn"
          title="会话列表"
          @click="ui.toggleSidebar()"
        >
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
            <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
          </svg>
        </button>

        <div class="chat-heading">
          <h1 class="chat-title" :title="currentTitle">{{ currentTitle }}</h1>
          <p class="chat-sub">
            <span v-if="sessions.current">{{ sessions.current.message_count }} 条消息</span>
            <span v-if="snapshot">知识库快照 {{ snapshot }}</span>
            <span v-if="!sessions.current">知识库来自校园公众号历史文章</span>
          </p>
        </div>

        <div class="chat-actions">
          <span class="user-chip" :title="auth.user?.email || ''">{{ auth.user?.email }}</span>
          <button type="button" class="text-btn" title="退出登录" @click="auth.logout()">退出</button>
          <button
            type="button"
            class="text-btn"
            :disabled="!sessions.currentId"
            @click="exportOpen = true"
          >
            导出
          </button>
          <div ref="menuRef" class="dropdown">
            <button
              type="button"
              class="icon-btn"
              title="更多操作"
              :disabled="!sessions.currentId"
              @click="menuOpen = !menuOpen"
            >
              <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
                <circle cx="5" cy="12" r="1.7" fill="currentColor" />
                <circle cx="12" cy="12" r="1.7" fill="currentColor" />
                <circle cx="19" cy="12" r="1.7" fill="currentColor" />
              </svg>
            </button>
            <div v-if="menuOpen" class="dropdown-menu">
              <button type="button" @click="handleFork">复制会话</button>
              <button type="button" @click="handleArchive">归档会话</button>
              <button type="button" class="danger" @click="handleDelete">删除会话</button>
            </div>
          </div>
        </div>
      </header>

      <MessageList :session-id="sessions.currentId" @suggest="handleSend" />

      <ChatInput
        :busy="busy"
        :disabled="sessions.creating"
        @send="handleSend"
        @stop="handleStop"
      />
    </main>

    <ExportDialog
      :open="exportOpen"
      :session-id="sessions.currentId"
      @close="exportOpen = false"
    />
  </div>
</template>

<style scoped>
.app-shell {
  display: flex;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: var(--bg);
}

.sidebar {
  width: 284px;
  flex: 0 0 284px;
  border-right: 1px solid var(--border);
  background: var(--bg-soft);
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.chat-main {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background:
    radial-gradient(1200px 400px at 50% -10%, var(--brand-glow), transparent 70%),
    var(--bg);
}

.chat-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 20px;
  border-bottom: 1px solid var(--border);
  backdrop-filter: blur(8px);
  background: var(--header-bg);
  z-index: 2;
}

.chat-heading {
  min-width: 0;
  flex: 1 1 auto;
}

.chat-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--text-strong);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.chat-sub {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--text-muted);
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.chat-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.user-chip {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--text-muted);
}

.menu-btn {
  display: none;
}

.sidebar-overlay {
  display: none;
}

@media (max-width: 767px) {
  .user-chip {
    max-width: 96px;
    font-size: 11px;
  }

  .menu-btn {
    display: inline-flex;
  }

  .sidebar {
    position: fixed;
    inset: 0 auto 0 0;
    z-index: 40;
    transform: translateX(-100%);
    transition: transform 0.2s ease;
    box-shadow: var(--shadow-lg);
    width: min(84vw, 320px);
    flex-basis: auto;
  }

  .sidebar.open {
    transform: translateX(0);
  }

  .sidebar-overlay {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 30;
    background: rgba(15, 23, 42, 0.38);
    backdrop-filter: blur(2px);
  }

  .chat-header {
    padding: 10px 12px;
    padding-top: calc(10px + env(safe-area-inset-top));
  }
}
</style>
