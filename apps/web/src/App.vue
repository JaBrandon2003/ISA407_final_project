<script setup lang="ts">
import { RouterView } from 'vue-router'
import ConfirmDialog from './components/ConfirmDialog.vue'
import { useUiStore } from './stores/ui'

const ui = useUiStore()
</script>

<template>
  <RouterView />

  <div class="toast-stack">
    <TransitionGroup name="toast">
      <div
        v-for="toast in ui.toasts"
        :key="toast.id"
        class="toast"
        :class="`toast-${toast.type}`"
      >
        {{ toast.message }}
      </div>
    </TransitionGroup>
  </div>

  <ConfirmDialog />
</template>
