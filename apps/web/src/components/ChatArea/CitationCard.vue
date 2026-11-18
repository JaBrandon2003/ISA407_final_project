<script setup lang="ts">
import { computed } from 'vue'
import type { Citation } from '../../types'
import { formatDate, isStale } from '../../utils/format'

const props = defineProps<{ citation: Citation; index: number }>()

const stale = computed(() => isStale(props.citation.publish_time))
const tooltip = computed(() => {
  const parts = [props.citation.account || '未知公众号', formatDate(props.citation.publish_time)]
  if (stale.value) parts.push('可能已过时')
  return parts.join(' · ')
})
</script>

<template>
  <a
    class="citation"
    :class="{ clickable: Boolean(citation.url) }"
    :href="citation.url || undefined"
    :target="citation.url ? '_blank' : undefined"
    rel="noopener noreferrer"
    :title="tooltip"
  >
    <span class="index">[{{ index }}]</span>
    <span class="title">{{ citation.title || '未命名文章' }}</span>
    <svg v-if="citation.url" class="arrow" viewBox="0 0 24 24" width="13" height="13" aria-hidden="true">
      <path d="M7 17 17 7M9 7h8v8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none" />
    </svg>
  </a>
</template>

<style scoped>
.citation {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 5px 9px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  text-decoration: none;
  color: inherit;
  min-width: 0;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.citation.clickable:hover {
  border-color: var(--brand);
  background: var(--brand-soft);
}

.index {
  flex: 0 0 auto;
  font-size: 11px;
  color: var(--brand);
  font-weight: 600;
}

.title {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 12.5px;
  color: var(--text-strong);
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.arrow {
  flex: 0 0 auto;
  color: var(--text-faint);
}
</style>
