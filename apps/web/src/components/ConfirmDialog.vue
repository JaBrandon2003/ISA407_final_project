<script setup lang="ts">
import { useUiStore } from '../stores/ui'

const ui = useUiStore()
</script>

<template>
  <Teleport to="body">
    <div v-if="ui.confirmState" class="modal-mask" @click.self="ui.resolveConfirm(false)">
      <div class="modal confirm-modal" role="dialog" aria-modal="true">
        <header class="modal-head">
          <h3>{{ ui.confirmState.title || '请确认' }}</h3>
          <button type="button" class="icon-btn" aria-label="关闭" @click="ui.resolveConfirm(false)">
            ×
          </button>
        </header>
        <p class="confirm-message">{{ ui.confirmState.message }}</p>
        <div class="confirm-actions">
          <button type="button" class="ghost-btn" @click="ui.resolveConfirm(false)">
            {{ ui.confirmState.cancelText || '取消' }}
          </button>
          <button
            type="button"
            :class="ui.confirmState.danger ? 'danger-btn' : 'primary-btn'"
            @click="ui.resolveConfirm(true)"
          >
            {{ ui.confirmState.confirmText || '确定' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.confirm-message {
  margin: 4px 0 20px;
  font-size: 13.5px;
  line-height: 1.7;
  color: var(--text);
}

.confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
