<script setup lang="ts">
import { computed } from 'vue'
import type { Progress } from '../../types'

const props = defineProps<{
  progress?: Progress
  status?: string
  hint?: string
}>()

const percent = computed(() => Math.min(100, Math.round(props.progress?.percent ?? 0)))
const failed = computed(() => props.status === 'failed')
const cancelled = computed(() => props.status === 'cancelled')
const label = computed(() => {
  if (failed.value) return '生成遇到问题'
  if (cancelled.value) return '已停止生成'
  return props.progress?.label || '正在思考…'
})
</script>

<template>
  <div class="agent-progress" :class="{ failed, cancelled }">
    <span class="dots" aria-hidden="true">
      <i />
      <i />
      <i />
    </span>
    <div class="body">
      <div class="row">
        <span class="label">{{ label }}</span>
        <span v-if="!failed && !cancelled" class="percent">{{ percent }}%</span>
      </div>
      <div
        class="track"
        role="progressbar"
        :aria-label="label"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="percent"
      >
        <div class="fill" :style="{ width: `${percent}%` }" />
      </div>
      <span v-if="hint && hint !== label" class="hint">{{ hint }}</span>
    </div>
  </div>
</template>

<style scoped>
.agent-progress {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 6px 12px;
  align-self: flex-start;
  margin-left: 42px;
  width: min(100%, 420px);
}

.dots {
  display: inline-flex;
  gap: 3px;
  padding-top: 7px;
}

.dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--brand);
  animation: bounce 1.2s infinite ease-in-out;
}

.dots i:nth-child(2) {
  animation-delay: 0.15s;
}

.dots i:nth-child(3) {
  animation-delay: 0.3s;
}

.body {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  font-size: 12.5px;
  color: var(--text-muted);
}

.label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.percent {
  font-variant-numeric: tabular-nums;
  color: var(--brand-strong);
  font-weight: 600;
}

.track {
  height: 4px;
  border-radius: 999px;
  background: var(--brand-soft);
  overflow: hidden;
}

.fill {
  height: 100%;
  border-radius: inherit;
  background: var(--brand);
  transition: width 0.32s ease;
}

.hint {
  font-size: 11.5px;
  color: var(--text-muted);
  opacity: 0.85;
}

.failed .fill,
.cancelled .fill {
  background: var(--text-muted);
}

.failed .label {
  color: var(--danger);
}

.cancelled .label {
  color: var(--text-muted);
}

@keyframes bounce {
  0%,
  80%,
  100% {
    transform: translateY(0);
    opacity: 0.5;
  }
  40% {
    transform: translateY(-4px);
    opacity: 1;
  }
}

@media (max-width: 767px) {
  .agent-progress {
    margin-left: 0;
    width: 100%;
  }
}
</style>
