<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { http } from '../../api/client'

const props = defineProps<{ fileId: string; alt?: string }>()

const src = ref('')
const failed = ref(false)
let objectUrl = ''

async function load(): Promise<void> {
  failed.value = false
  try {
    const { data } = await http.get(`/files/${props.fileId}/content`, { responseType: 'blob' })
    objectUrl = URL.createObjectURL(data as Blob)
    src.value = objectUrl
  } catch {
    failed.value = true
  }
}

function open(): void {
  if (src.value) window.open(src.value, '_blank', 'noopener')
}

watch(
  () => props.fileId,
  () => {
    if (objectUrl) URL.revokeObjectURL(objectUrl)
    src.value = ''
    void load()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  if (objectUrl) URL.revokeObjectURL(objectUrl)
})
</script>

<template>
  <button v-if="src" type="button" class="authed-image" :title="alt || '查看大图'" @click="open">
    <img :src="src" :alt="alt || '附件图片'" loading="lazy" />
  </button>
  <span v-else-if="failed" class="image-fallback">图片加载失败</span>
  <span v-else class="image-loading">加载图片…</span>
</template>

<style scoped>
.authed-image {
  padding: 0;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--hover);
  cursor: zoom-in;
  overflow: hidden;
  line-height: 0;
}

.authed-image img {
  max-width: 180px;
  max-height: 180px;
  object-fit: cover;
  display: block;
}

.image-fallback,
.image-loading {
  font-size: 12px;
  color: var(--text-faint);
}
</style>
