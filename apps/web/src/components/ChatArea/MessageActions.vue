<script setup lang="ts">
defineProps<{ role: string; status: string; busy?: boolean }>()
const emit = defineEmits<{
  copy: []
  regenerate: []
  delete: []
  retry: []
}>()
</script>

<template>
  <div class="message-actions">
    <button type="button" @click="emit('copy')">复制</button>
    <button
      v-if="role === 'assistant' && status !== 'failed' && !busy"
      type="button"
      @click="emit('regenerate')"
    >
      重新生成
    </button>
    <button v-if="status === 'failed'" type="button" @click="emit('retry')">重试</button>
    <button v-if="!busy" type="button" class="danger" @click="emit('delete')">删除</button>
    <slot />
  </div>
</template>

<style scoped>
.message-actions {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.message-actions button {
  border: none;
  background: transparent;
  color: var(--text-faint);
  font-size: 12px;
  padding: 3px 7px;
  border-radius: 7px;
  cursor: pointer;
}

.message-actions button:hover {
  background: var(--hover);
  color: var(--text-strong);
}

.message-actions button.danger:hover {
  color: var(--danger);
  background: var(--danger-soft);
}

@media (hover: none) {
  .message-actions {
    opacity: 1;
  }
}
</style>
