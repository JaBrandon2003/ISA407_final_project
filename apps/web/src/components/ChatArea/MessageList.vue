<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useChatStore } from '../../stores/chat'
import { useAutoScroll } from '../../composables/useAutoScroll'
import MessageItem from './MessageItem.vue'
import AgentProgress from './AgentProgress.vue'

const props = defineProps<{ sessionId: string }>()
const emit = defineEmits<{ suggest: [text: string] }>()

const SUGGESTIONS = [
  '最近有哪些社团在招新？',
  '期末图书馆开放时间是什么时候？',
  '学校最近有什么讲座或活动？',
  '奖学金申请需要准备什么材料？',
]

const chat = useChatStore()
const scroller = ref<HTMLElement | null>(null)
const { showButton, onScroll, scrollToBottom, keepAtBottom } = useAutoScroll(scroller)

const messages = computed(() => chat.bySession[props.sessionId] ?? [])
const loading = computed(() => Boolean(chat.loading[props.sessionId]))
const streaming = computed(() => chat.streaming === props.sessionId)
const hasOlder = computed(() => Boolean(chat.cursors[props.sessionId]))
const lastContent = computed(() => messages.value[messages.value.length - 1]?.content ?? '')
const streamingMessage = computed(() => {
  const last = messages.value[messages.value.length - 1]
  return last && last.role === 'assistant' ? last : null
})

watch(
  () => [messages.value.length, lastContent.value],
  () => {
    void keepAtBottom()
  },
)

watch(
  () => props.sessionId,
  async (id) => {
    if (!id) return
    await chat.ensure(id)
    scrollToBottom()
  },
  { immediate: true },
)

async function loadOlder(): Promise<void> {
  await chat.loadOlder(props.sessionId)
}
</script>

<template>
  <div ref="scroller" class="message-scroll" @scroll.passive="onScroll">
    <div class="message-inner">
      <button
        v-if="hasOlder"
        type="button"
        class="load-older"
        :disabled="loading"
        @click="loadOlder"
      >
        {{ loading ? '加载中…' : '加载更早的消息' }}
      </button>

      <div v-if="!sessionId" class="chat-empty">
        <div class="empty-mark">校</div>
        <h2>校园助手，帮你找到校园里的答案</h2>
        <p>收录校园公众号的历史文章，回答会附带公众号与发布时间，可直接跳转原文。</p>
        <div class="suggestions">
          <button
            v-for="item in SUGGESTIONS"
            :key="item"
            type="button"
            @click="emit('suggest', item)"
          >
            {{ item }}
          </button>
        </div>
      </div>

      <div v-else-if="loading && !messages.length" class="chat-empty">
        <p>正在加载消息…</p>
      </div>

      <div v-else-if="!messages.length" class="chat-empty">
        <div class="empty-mark">校</div>
        <h2>开始新的对话</h2>
        <p>可以问活动通知、开放时间、社团招新、奖助学金等校园公众号里写过的事。</p>
        <div class="suggestions">
          <button
            v-for="item in SUGGESTIONS"
            :key="item"
            type="button"
            @click="emit('suggest', item)"
          >
            {{ item }}
          </button>
        </div>
      </div>

      <MessageItem
        v-for="message in messages"
        :key="message.id"
        :message="message"
        :session-id="sessionId"
      />

      <AgentProgress
        v-if="streaming && streamingMessage"
        :progress="streamingMessage.progress"
        :status="streamingMessage.status"
        :hint="chat.hint"
      />

      <p v-if="chat.error && !streaming" class="chat-error">
        {{ chat.error }}
      </p>
    </div>

    <Transition name="fade">
      <button
        v-if="showButton"
        type="button"
        class="to-bottom"
        title="回到底部"
        @click="scrollToBottom(true)"
      >
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path d="M12 5v14M6 13l6 6 6-6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none" />
        </svg>
      </button>
    </Transition>
  </div>
</template>

<style scoped>
.message-scroll {
  position: relative;
  flex: 1 1 auto;
  overflow-y: auto;
  scroll-behavior: smooth;
  overscroll-behavior: contain;
}

.message-inner {
  max-width: 820px;
  margin: 0 auto;
  padding: 24px 20px 12px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.load-older {
  align-self: center;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--text-muted);
  border-radius: 999px;
  padding: 5px 14px;
  font-size: 12px;
  cursor: pointer;
}

.load-older:hover:not(:disabled) {
  color: var(--brand);
  border-color: var(--brand);
}

.chat-empty {
  margin: auto;
  padding: 48px 8px 24px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.empty-mark {
  width: 52px;
  height: 52px;
  border-radius: 16px;
  display: grid;
  place-items: center;
  background: var(--brand);
  color: #fff;
  font-size: 24px;
  font-weight: 700;
  box-shadow: 0 8px 24px var(--brand-soft);
}

.chat-empty h2 {
  margin: 6px 0 0;
  font-size: 19px;
  color: var(--text-strong);
}

.chat-empty p {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-muted);
  max-width: 460px;
}

.suggestions {
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
}

.suggestions button {
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--text);
  border-radius: 999px;
  padding: 7px 14px;
  font-size: 12.5px;
  cursor: pointer;
  transition: all 0.16s ease;
}

.suggestions button:hover {
  border-color: var(--brand);
  color: var(--brand-strong);
  background: var(--brand-soft);
}

.chat-error {
  margin: 0;
  padding: 8px 12px;
  border-radius: 9px;
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 12.5px;
}

.to-bottom {
  position: sticky;
  bottom: 12px;
  left: 50%;
  transform: translateX(-50%);
  width: 34px;
  height: 34px;
  border-radius: 50%;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--text-muted);
  display: grid;
  place-items: center;
  cursor: pointer;
  box-shadow: var(--shadow);
}

.to-bottom:hover {
  color: var(--brand);
  border-color: var(--brand);
}

@media (max-width: 767px) {
  .message-inner {
    padding: 16px 12px 8px;
    gap: 14px;
  }
}
</style>
