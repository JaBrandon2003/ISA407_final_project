import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface ToastItem {
  id: number
  message: string
  type: 'info' | 'success' | 'error'
}

export interface ConfirmOptions {
  title?: string
  message: string
  confirmText?: string
  cancelText?: string
  danger?: boolean
}

let seed = 0

export const useUiStore = defineStore('ui', () => {
  const toasts = ref<ToastItem[]>([])
  const confirmState = ref<ConfirmOptions | null>(null)
  const sidebarOpen = ref(false)
  let resolver: ((value: boolean) => void) | null = null

  function notify(message: string, type: ToastItem['type'] = 'info'): void {
    const id = ++seed
    toasts.value.push({ id, message, type })
    window.setTimeout(() => {
      toasts.value = toasts.value.filter((item) => item.id !== id)
    }, 2600)
  }

  function confirm(options: ConfirmOptions): Promise<boolean> {
    confirmState.value = options
    return new Promise((resolve) => {
      resolver = resolve
    })
  }

  function resolveConfirm(value: boolean): void {
    resolver?.(value)
    resolver = null
    confirmState.value = null
  }

  function toggleSidebar(open?: boolean): void {
    sidebarOpen.value = open ?? !sidebarOpen.value
  }

  return { toasts, confirmState, sidebarOpen, notify, confirm, resolveConfirm, toggleSidebar }
})
