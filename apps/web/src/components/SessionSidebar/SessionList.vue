<script setup lang="ts">
import { computed, ref } from 'vue'
import { useDebounceFn } from '@vueuse/core'
import SessionItem from './SessionItem.vue'
import { useSessionStore } from '../../stores/session'

const sessions = useSessionStore()
const keyword = ref(sessions.query)

const runSearch = useDebounceFn(() => {
  void sessions.search(keyword.value)
}, 260)

const items = computed(() => sessions.items)

function onSearch(): void {
  void runSearch()
}

async function createSession(): Promise<void> {
  await sessions.create()
}

async function rename(id: string, title: string): Promise<void> {
  await sessions.rename(id, title)
}

async function remove(id: string): Promise<void> {
  await sessions.remove(id)
}
</script>

<template>
  <div class="session-sidebar">
    <div class="sidebar-brand">
      <span class="brand-mark">校</span>
      <div class="brand-text">
        <strong>校园助手</strong>
        <span>公众号知识库</span>
      </div>
      <button type="button" class="icon-btn new-btn" title="新建会话" @click="createSession">
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
        </svg>
      </button>
    </div>

    <div class="sidebar-search">
      <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
        <circle cx="11" cy="11" r="6.5" stroke="currentColor" stroke-width="1.7" fill="none" />
        <path d="m16 16 4 4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
      </svg>
      <input
        v-model="keyword"
        type="search"
        placeholder="搜索会话标题"
        @input="onSearch"
      />
    </div>

    <div class="session-list">
      <p v-if="sessions.loading && !items.length" class="list-tip">正在加载会话…</p>
      <p v-else-if="sessions.error && !items.length" class="list-tip error">
        {{ sessions.error }}
        <button type="button" class="link-btn" @click="sessions.load()">重试</button>
      </p>
      <p v-else-if="!items.length" class="list-tip">还没有会话，点右上角 + 开始吧</p>

      <SessionItem
        v-for="item in items"
        :key="item.id"
        :session="item"
        :active="item.id === sessions.currentId"
        @select="sessions.select(item.id)"
        @rename="rename(item.id, $event)"
        @delete="remove(item.id)"
        @archive="sessions.archive(item.id)"
        @fork="sessions.fork(item.id)"
      />

      <button
        v-if="sessions.hasMore"
        type="button"
        class="load-more"
        :disabled="sessions.loadingMore"
        @click="sessions.loadMore()"
      >
        {{ sessions.loadingMore ? '加载中…' : '加载更多' }}
      </button>
    </div>

    <p class="sidebar-foot">内容来自校园公众号历史文章，仅供参考。</p>
  </div>
</template>

<style scoped>
.session-sidebar {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
}

.sidebar-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 14px 10px;
}

.brand-mark {
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  border-radius: 10px;
  background: var(--brand);
  color: #fff;
  font-weight: 700;
  display: grid;
  place-items: center;
}

.brand-text {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  line-height: 1.3;
  min-width: 0;
}

.brand-text strong {
  font-size: 14px;
  color: var(--text-strong);
}

.brand-text span {
  font-size: 11px;
  color: var(--text-muted);
}

.sidebar-search {
  margin: 4px 12px 8px;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--bg);
  color: var(--text-muted);
}

.sidebar-search input {
  flex: 1 1 auto;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font: inherit;
  font-size: 13px;
  color: var(--text-strong);
}

.sidebar-search input::-webkit-search-cancel-button {
  display: none;
}

.session-list {
  flex: 1 1 auto;
  overflow-y: auto;
  padding: 4px 8px 12px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.list-tip {
  margin: 12px 8px;
  font-size: 12px;
  color: var(--text-muted);
  line-height: 1.6;
}

.list-tip.error {
  color: var(--danger);
}

.load-more {
  margin: 8px auto 4px;
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--text-muted);
  border-radius: 999px;
  padding: 5px 14px;
  font-size: 12px;
  cursor: pointer;
}

.load-more:hover:not(:disabled) {
  color: var(--brand);
  border-color: var(--brand);
}

.sidebar-foot {
  margin: 0;
  padding: 10px 16px calc(10px + env(safe-area-inset-bottom));
  font-size: 11px;
  line-height: 1.5;
  color: var(--text-faint);
  border-top: 1px solid var(--border);
}
</style>
