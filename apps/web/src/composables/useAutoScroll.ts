import { nextTick, ref, type Ref } from 'vue'

export function useAutoScroll(container: Ref<HTMLElement | null>) {
  const pinned = ref(true)
  const showButton = ref(false)

  function onScroll() {
    const el = container.value
    if (!el) return
    const gap = el.scrollHeight - el.scrollTop - el.clientHeight
    pinned.value = gap < 80
    showButton.value = !pinned.value
  }

  function scrollToBottom(smooth = false) {
    const el = container.value
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  }

  async function keepAtBottom() {
    if (!pinned.value) return
    await nextTick()
    scrollToBottom()
  }

  return { pinned, showButton, onScroll, scrollToBottom, keepAtBottom }
}
