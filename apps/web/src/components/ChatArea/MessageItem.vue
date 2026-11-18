<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Message } from '../../types'
import { useChatStore } from '../../stores/chat'
import { useUiStore } from '../../stores/ui'
import { copyText } from '../../composables/useClipboard'
import { htmlToText, renderMarkdown } from '../../utils/markdown'
import { formatTime } from '../../utils/format'
import AuthedImage from './AuthedImage.vue'
import CitationCard from './CitationCard.vue'
import MessageActions from './MessageActions.vue'

const props = defineProps<{ message: Message; sessionId: string }>()

const chat = useChatStore()
const ui = useUiStore()

const isUser = computed(() => props.message.role === 'user')
const streaming = computed(() => props.message.status === 'streaming')
const html = computed(() => (isUser.value ? '' : renderMarkdown(props.message.content)))
const attachmentIds = computed(() =>
  (props.message.attachments || [])
    .map((item) => (typeof item === 'string' ? item : item.id))
    .filter((id) => Boolean(id)),
)
const citations = computed(() => props.message.citations || [])
const citationsOpen = ref(false)
const busy = computed(() => chat.busy)

async function copy(): Promise<void> {
  const rendered = isUser.value ? props.message.content : htmlToText(html.value)
  const text = await chat.plainText(props.message, rendered)
  const ok = await copyText(text)
  ui.notify(ok ? '已复制' : '复制失败', ok ? 'success' : 'error')
}

async function remove(): Promise<void> {
  const ok = await ui.confirm({
    message: '确定删除这条消息吗？删除后会话上下文会重建。',
    confirmText: '删除',
    danger: true,
  })
  if (!ok) return
  await chat.removeMessage(props.sessionId, props.message.id)
  ui.notify('消息已删除', 'success')
}

async function regenerate(): Promise<void> {
  await chat.regenerate(props.sessionId, props.message.id)
}

async function retry(): Promise<void> {
  await chat.retry(props.sessionId, props.message)
}
</script>

<template>
  <article class="message" :class="isUser ? 'from-user' : 'from-assistant'">
    <div class="avatar" :class="{ assistant: !isUser }">{{ isUser ? '我' : '校' }}</div>

    <div class="body">
      <div class="meta">
        <span class="author">{{ isUser ? '我' : '校园助手' }}</span>
        <span v-if="message.created_at" class="time">{{ formatTime(message.created_at) }}</span>
      </div>

      <div v-if="attachmentIds.length" class="attachments">
        <AuthedImage
          v-for="(id, index) in attachmentIds"
          :key="index"
          :file-id="id"
          :alt="`附件图片 ${index + 1}`"
        />
      </div>

      <div v-if="isUser" class="user-text">{{ message.content }}</div>
      <div v-else class="markdown-body" v-html="html" />
      <span v-if="streaming" class="caret" aria-hidden="true" />

      <p v-if="message.status === 'failed'" class="msg-state error">
        {{ message.error || '生成失败，请重试' }}
      </p>
      <p v-else-if="message.status === 'cancelled'" class="msg-state">已停止生成</p>

      <div v-if="citations.length" class="citations">
        <button
          type="button"
          class="citations-toggle"
          :aria-expanded="citationsOpen"
          @click="citationsOpen = !citationsOpen"
        >
          <span>参考来源 {{ citations.length }}</span>
          <svg
            class="chevron"
            :class="{ open: citationsOpen }"
            viewBox="0 0 24 24"
            width="13"
            height="13"
            aria-hidden="true"
          >
            <path d="m6 9 6 6 6-6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none" />
          </svg>
        </button>
        <div v-show="citationsOpen" class="citations-list">
          <CitationCard
            v-for="(citation, index) in citations"
            :key="`${citation.doc_id}-${index}`"
            :citation="citation"
            :index="index + 1"
          />
        </div>
      </div>

      <MessageActions
        v-if="!streaming"
        :role="message.role"
        :status="message.status"
        :busy="busy"
        @copy="copy"
        @regenerate="regenerate"
        @delete="remove"
        @retry="retry"
      />
    </div>
  </article>
</template>

<style scoped>
.message {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.message.from-user {
  flex-direction: row-reverse;
}

.avatar {
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  font-size: 13px;
  font-weight: 600;
  background: var(--hover);
  color: var(--text-muted);
}

.avatar.assistant {
  background: var(--brand);
  color: #fff;
}

.body {
  min-width: 0;
  max-width: min(680px, 88%);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.message.from-user .body {
  align-items: flex-end;
}

.meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11.5px;
  color: var(--text-faint);
}

.message.from-user .meta {
  flex-direction: row-reverse;
}

.author {
  font-weight: 600;
  color: var(--text-muted);
}

.user-text {
  padding: 10px 14px;
  border-radius: 14px 4px 14px 14px;
  background: var(--brand);
  color: #fff;
  font-size: 14px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
}

.message.from-assistant .markdown-body {
  padding: 12px 16px;
  border-radius: 4px 14px 14px 14px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  font-size: 14px;
  line-height: 1.72;
  color: var(--text-strong);
  word-break: break-word;
}

.caret {
  display: inline-block;
  width: 6px;
  height: 14px;
  margin-left: 2px;
  background: var(--brand);
  animation: blink 1s steps(2, start) infinite;
}

@keyframes blink {
  to {
    visibility: hidden;
  }
}

.attachments {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.message:hover :deep(.message-actions),
.message :deep(.message-actions:focus-within) {
  opacity: 1;
}

.msg-state {
  margin: 0;
  font-size: 12.5px;
  color: var(--text-muted);
}

.msg-state.error {
  color: var(--danger);
}

.citations {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
}

.citations-toggle {
  align-self: flex-start;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: none;
  background: none;
  padding: 2px 0;
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--text-faint);
  cursor: pointer;
  transition: color 0.15s ease;
}

.citations-toggle:hover {
  color: var(--brand-strong);
}

.chevron {
  transition: transform 0.16s ease;
}

.chevron.open {
  transform: rotate(180deg);
}

.citations-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-top: 2px;
}

@media (max-width: 767px) {
  .body {
    max-width: calc(100% - 42px);
  }

  .avatar {
    display: none;
  }

  .body {
    max-width: 100%;
  }
}
</style>
