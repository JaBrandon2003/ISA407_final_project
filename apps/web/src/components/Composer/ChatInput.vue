<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import AttachmentTray from './AttachmentTray.vue'
import type { PendingAttachment } from '../../types'
import { useFileStore } from '../../stores/file'
import { useUiStore } from '../../stores/ui'
import { formatSize } from '../../utils/format'

const props = defineProps<{ busy?: boolean; disabled?: boolean }>()
const emit = defineEmits<{
  send: [text: string, attachments: string[]]
  stop: []
}>()

const MAX_LENGTH = 4000
const MAX_IMAGE_BYTES = 20 * 1024 * 1024

const draft = ref('')
const pending = ref<PendingAttachment[]>([])
const composing = ref(false)
const dragging = ref(false)
const textarea = ref<HTMLTextAreaElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

const files = useFileStore()
const ui = useUiStore()

const remaining = computed(() => MAX_LENGTH - draft.value.length)
const uploading = computed(() => pending.value.some((item) => item.uploading))
const canSend = computed(
  () => !props.busy && !props.disabled && draft.value.trim().length > 0 && !uploading.value,
)

function resize(): void {
  const el = textarea.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 200)}px`
}

watch(draft, () => {
  resize()
})

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Enter') return
  if (event.shiftKey || composing.value || event.isComposing) return
  event.preventDefault()
  submit()
}

function submit(): void {
  if (!canSend.value) {
    if (uploading.value) ui.notify('图片还在上传中，请稍候', 'info')
    return
  }
  const text = draft.value.trim()
  if (!text) return
  const attachments = pending.value
    .filter((item) => item.fileId && !item.error)
    .map((item) => item.fileId)
  emit('send', text, attachments)
  draft.value = ''
  clearPending()
  void nextTick(resize)
}

function clearPending(): void {
  pending.value.forEach((item) => URL.revokeObjectURL(item.preview))
  pending.value = []
}

function removeAttachment(key: string): void {
  const target = pending.value.find((item) => item.key === key)
  if (target) URL.revokeObjectURL(target.preview)
  pending.value = pending.value.filter((item) => item.key !== key)
}

async function addFile(file: File): Promise<void> {
  if (!file.type.startsWith('image/')) {
    ui.notify('目前仅支持图片附件', 'error')
    return
  }
  if (file.size > MAX_IMAGE_BYTES) {
    ui.notify(`图片不能超过 ${formatSize(MAX_IMAGE_BYTES)}`, 'error')
    return
  }
  const item: PendingAttachment = {
    key: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    name: file.name || '图片',
    size: file.size,
    preview: URL.createObjectURL(file),
    uploading: true,
    fileId: '',
    error: '',
  }
  pending.value.push(item)
  try {
    const uploaded = await files.upload(file)
    item.fileId = uploaded.id
  } catch (err) {
    item.error = err instanceof Error ? err.message : '上传失败'
    ui.notify(item.error, 'error')
  } finally {
    item.uploading = false
  }
}

function onFilesPicked(event: Event): void {
  const input = event.target as HTMLInputElement
  const list = Array.from(input.files || [])
  list.forEach((file) => void addFile(file))
  input.value = ''
}

function onPaste(event: ClipboardEvent): void {
  const items = event.clipboardData?.items
  if (!items) return
  const images: File[] = []
  for (const item of Array.from(items)) {
    if (item.kind === 'file' && item.type.startsWith('image/')) {
      const file = item.getAsFile()
      if (file) images.push(file)
    }
  }
  if (images.length) {
    event.preventDefault()
    images.forEach((file) => void addFile(file))
  }
}

function onDragOver(event: DragEvent): void {
  if (props.disabled) return
  event.preventDefault()
  dragging.value = true
}

function onDragLeave(): void {
  dragging.value = false
}

function onDrop(event: DragEvent): void {
  dragging.value = false
  event.preventDefault()
  const list = event.dataTransfer?.files
  if (!list?.length) return
  Array.from(list).forEach((file) => void addFile(file))
}

onBeforeUnmount(() => {
  clearPending()
})
</script>

<template>
  <div
    class="composer"
    :class="{ dragging }"
    @dragover="onDragOver"
    @dragleave="onDragLeave"
    @drop="onDrop"
  >
    <div v-if="dragging" class="drop-mask">松开鼠标上传图片</div>

    <div class="composer-inner">
      <AttachmentTray :items="pending" @remove="removeAttachment" />

      <div class="composer-box">
        <textarea
          ref="textarea"
          v-model="draft"
          rows="1"
          :maxlength="MAX_LENGTH"
          :disabled="disabled"
          placeholder="问问校园里的事，例如：最近有哪些社团在招新？"
          @input="resize"
          @keydown="onKeydown"
          @compositionstart="composing = true"
          @compositionend="composing = false"
          @paste="onPaste"
        />

        <div class="composer-bar">
          <div class="left">
            <button
              type="button"
              class="icon-btn"
              title="上传图片"
              :disabled="disabled"
              @click="fileInput?.click()"
            >
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
                <rect x="3.5" y="5" width="17" height="14" rx="2.4" stroke="currentColor" stroke-width="1.6" fill="none" />
                <circle cx="9" cy="10" r="1.6" fill="currentColor" />
                <path d="m5 17 4.5-4.2 3.2 2.9 3-2.6L19 17" stroke="currentColor" stroke-width="1.6" fill="none" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>
            <input ref="fileInput" type="file" accept="image/*" multiple hidden @change="onFilesPicked" />
            <span class="tip">Enter 发送 · Shift+Enter 换行</span>
          </div>

          <div class="right">
            <span v-if="draft.length > MAX_LENGTH - 200" class="counter">{{ remaining }}</span>
            <button v-if="busy" type="button" class="send-btn stop" @click="emit('stop')">
              停止
            </button>
            <button v-else type="button" class="send-btn" :disabled="!canSend" @click="submit">
              发送
            </button>
          </div>
        </div>
      </div>

      <p class="note">回答基于校园公众号历史文章，仅供参考，请以官方通知为准。</p>
    </div>
  </div>
</template>

<style scoped>
.composer {
  position: relative;
  padding: 10px 20px calc(12px + env(safe-area-inset-bottom));
  border-top: 1px solid var(--border);
  background: var(--header-bg);
  backdrop-filter: blur(8px);
}

.composer.dragging {
  background: var(--brand-soft);
}

.drop-mask {
  position: absolute;
  inset: 6px 12px;
  border: 2px dashed var(--brand);
  border-radius: 14px;
  display: grid;
  place-items: center;
  color: var(--brand-strong);
  font-size: 13px;
  background: var(--bg-elevated);
  z-index: 3;
  pointer-events: none;
}

.composer-inner {
  max-width: 820px;
  margin: 0 auto;
}

.composer-box {
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--bg-elevated);
  box-shadow: var(--shadow);
  padding: 8px 10px 6px;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.composer-box:focus-within {
  border-color: var(--brand);
  box-shadow: 0 0 0 3px var(--brand-soft);
}

textarea {
  width: 100%;
  box-sizing: border-box;
  border: none;
  outline: none;
  resize: none;
  background: transparent;
  color: var(--text-strong);
  font: inherit;
  font-size: 14px;
  line-height: 1.6;
  max-height: 200px;
  padding: 4px 4px 2px;
}

.composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.tip {
  font-size: 11px;
  color: var(--text-faint);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.counter {
  font-size: 11px;
  color: var(--warning);
}

.send-btn {
  border: none;
  border-radius: 9px;
  background: var(--brand);
  color: #fff;
  font-size: 13px;
  font-weight: 500;
  padding: 7px 18px;
  cursor: pointer;
  transition: opacity 0.15s ease, background 0.15s ease;
}

.send-btn:hover:not(:disabled) {
  background: var(--brand-strong);
}

.send-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.send-btn.stop {
  background: var(--danger);
}

.note {
  margin: 6px 2px 0;
  font-size: 11px;
  color: var(--text-faint);
  text-align: center;
}

@media (max-width: 767px) {
  .composer {
    padding: 8px 12px calc(10px + env(safe-area-inset-bottom));
  }

  .tip {
    display: none;
  }
}
</style>
