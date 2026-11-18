<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { onClickOutside } from '@vueuse/core'
import type { Session } from '../../types'
import { formatTime } from '../../utils/format'

const props = defineProps<{ session: Session; active: boolean }>()
const emit = defineEmits<{
  select: []
  rename: [title: string]
  delete: []
  archive: []
  fork: []
}>()

const root = ref<HTMLElement | null>(null)
const menuOpen = ref(false)
const editing = ref(false)
const draft = ref('')
const input = ref<HTMLInputElement | null>(null)

onClickOutside(root, () => {
  menuOpen.value = false
})

function onClick(): void {
  if (editing.value) return
  emit('select')
}

async function startRename(): Promise<void> {
  menuOpen.value = false
  editing.value = true
  draft.value = props.session.title
  await nextTick()
  input.value?.focus()
  input.value?.select()
}

function submitRename(): void {
  if (!editing.value) return
  editing.value = false
  const title = draft.value.trim()
  if (title && title !== props.session.title) emit('rename', title)
}

function cancelRename(): void {
  editing.value = false
}

function pick(action: 'rename' | 'fork' | 'archive' | 'delete'): void {
  menuOpen.value = false
  if (action === 'rename') void startRename()
  else if (action === 'fork') emit('fork')
  else if (action === 'archive') emit('archive')
  else emit('delete')
}
</script>

<template>
  <div
    ref="root"
    class="session-item"
    :class="{ active }"
    role="button"
    tabindex="0"
    @click="onClick"
    @keydown.enter="onClick"
    @dblclick="startRename"
  >
    <div class="session-main">
      <input
        v-if="editing"
        ref="input"
        v-model="draft"
        class="session-rename"
        maxlength="50"
        @click.stop
        @keydown.enter.prevent="submitRename"
        @keydown.esc="cancelRename"
        @blur="submitRename"
      />
      <span v-else class="session-title">{{ session.title }}</span>
      <span class="session-meta">
        {{ formatTime(session.last_message_at || session.updated_at) }}
        <template v-if="session.message_count">· {{ session.message_count }} 条</template>
      </span>
    </div>

    <div class="session-more" @click.stop>
      <button
        type="button"
        class="icon-btn small"
        title="更多"
        @click="menuOpen = !menuOpen"
      >
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
          <circle cx="5" cy="12" r="1.6" fill="currentColor" />
          <circle cx="12" cy="12" r="1.6" fill="currentColor" />
          <circle cx="19" cy="12" r="1.6" fill="currentColor" />
        </svg>
      </button>
      <div v-if="menuOpen" class="dropdown-menu right">
        <button type="button" @click="pick('rename')">重命名</button>
        <button type="button" @click="pick('fork')">复制会话</button>
        <button type="button" @click="pick('archive')">归档</button>
        <button type="button" class="danger" @click="pick('delete')">删除</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.session-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 9px 8px 9px 10px;
  border-radius: 10px;
  cursor: pointer;
  color: var(--text);
  transition: background 0.16s ease;
}

.session-item:hover {
  background: var(--hover);
}

.session-item.active {
  background: var(--brand-soft);
  color: var(--text-strong);
}

.session-main {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.session-title {
  font-size: 13.5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.session-item.active .session-title {
  font-weight: 600;
  color: var(--brand-strong);
}

.session-meta {
  font-size: 11px;
  color: var(--text-faint);
}

.session-rename {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--brand);
  border-radius: 7px;
  padding: 3px 6px;
  font: inherit;
  font-size: 13px;
  outline: none;
  background: var(--bg);
  color: var(--text-strong);
}

.session-more {
  position: relative;
  flex: 0 0 auto;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.session-item:hover .session-more,
.session-item.active .session-more {
  opacity: 1;
}

@media (hover: none) {
  .session-more {
    opacity: 1;
  }
}
</style>
