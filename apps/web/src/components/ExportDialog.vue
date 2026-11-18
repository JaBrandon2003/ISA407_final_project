<script setup lang="ts">
import { ref } from 'vue'
import { downloadExport } from '../api/sessions'
import { useUiStore } from '../stores/ui'

const props = defineProps<{ open: boolean; sessionId: string }>()
const emit = defineEmits<{ close: [] }>()

const ui = useUiStore()
const busy = ref<'md' | 'json' | ''>('')

async function pick(format: 'md' | 'json'): Promise<void> {
  if (!props.sessionId || busy.value) return
  busy.value = format
  try {
    await downloadExport(props.sessionId, format)
    emit('close')
    ui.notify('导出完成', 'success')
  } catch (err) {
    ui.notify(err instanceof Error ? err.message : '导出失败', 'error')
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="modal-mask" @click.self="emit('close')">
      <div class="modal">
        <header class="modal-head">
          <h3>导出会话</h3>
          <button type="button" class="icon-btn" aria-label="关闭" @click="emit('close')">×</button>
        </header>

        <p class="modal-desc">选择导出格式，文件会直接下载到本地。</p>

        <div class="export-options">
          <button type="button" :disabled="Boolean(busy)" @click="pick('md')">
            <strong>Markdown</strong>
            <span>带引用脚注，适合整理成笔记或文档</span>
            <em v-if="busy === 'md'">导出中…</em>
          </button>
          <button type="button" :disabled="Boolean(busy)" @click="pick('json')">
            <strong>JSON</strong>
            <span>完整结构数据，适合程序处理或备份</span>
            <em v-if="busy === 'json'">导出中…</em>
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.export-options {
  display: grid;
  gap: 10px;
}

.export-options button {
  display: flex;
  flex-direction: column;
  gap: 3px;
  text-align: left;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg);
  cursor: pointer;
  font: inherit;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.export-options button:hover:not(:disabled) {
  border-color: var(--brand);
  background: var(--brand-soft);
}

.export-options strong {
  font-size: 14px;
  color: var(--text-strong);
}

.export-options span {
  font-size: 12px;
  color: var(--text-muted);
}

.export-options em {
  font-style: normal;
  font-size: 12px;
  color: var(--brand);
}
</style>
