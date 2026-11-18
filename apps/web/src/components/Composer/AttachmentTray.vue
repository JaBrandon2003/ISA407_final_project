<script setup lang="ts">
import type { PendingAttachment } from '../../types'
import { formatSize } from '../../utils/format'

defineProps<{ items: PendingAttachment[] }>()
const emit = defineEmits<{ remove: [key: string] }>()
</script>

<template>
  <div v-if="items.length" class="tray">
    <div v-for="item in items" :key="item.key" class="tray-item" :class="{ failed: item.error }">
      <img :src="item.preview" :alt="item.name" />
      <div class="tray-info">
        <span class="tray-name">{{ item.name }}</span>
        <span class="tray-size">{{ formatSize(item.size) }}</span>
      </div>
      <span v-if="item.uploading" class="tray-state">上传中…</span>
      <span v-else-if="item.error" class="tray-state error">{{ item.error }}</span>
      <button type="button" class="tray-remove" title="移除" @click="emit('remove', item.key)">
        ×
      </button>
    </div>
  </div>
</template>

<style scoped>
.tray {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.tray-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 26px 5px 5px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--bg-elevated);
  max-width: 260px;
}

.tray-item.failed {
  border-color: var(--danger);
}

.tray-item img {
  width: 38px;
  height: 38px;
  border-radius: 7px;
  object-fit: cover;
  flex: 0 0 38px;
  background: var(--hover);
}

.tray-info {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.tray-name {
  font-size: 12px;
  color: var(--text-strong);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tray-size {
  font-size: 11px;
  color: var(--text-faint);
}

.tray-state {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
}

.tray-state.error {
  color: var(--danger);
}

.tray-remove {
  position: absolute;
  top: 2px;
  right: 2px;
  width: 20px;
  height: 20px;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--text-muted);
  font-size: 15px;
  line-height: 1;
  cursor: pointer;
  display: grid;
  place-items: center;
}

.tray-remove:hover {
  background: var(--hover);
  color: var(--danger);
}
</style>
