<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AuthShell from '../components/AuthShell.vue'
import { apiError } from '../api/client'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const email = ref('')
const password = ref('')
const error = ref('')
const submitting = ref(false)

async function submit(): Promise<void> {
  if (submitting.value) return
  error.value = ''
  if (!email.value.trim() || !password.value) {
    error.value = '请输入学生邮箱和密码'
    return
  }
  submitting.value = true
  try {
    await auth.login(email.value, password.value)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.replace(redirect)
  } catch (err) {
    error.value = apiError(err)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthShell>
    <form class="auth-form" @submit.prevent="submit">
      <label class="auth-label" for="email">学生邮箱</label>
      <input
        id="email"
        v-model="email"
        class="auth-input"
        type="email"
        placeholder="请输入西浦学生邮箱"
        autocomplete="username"
      />

      <label class="auth-label" for="password">密码</label>
      <input
        id="password"
        v-model="password"
        class="auth-input"
        type="password"
        placeholder="请输入密码"
        autocomplete="current-password"
      />

      <p v-if="error" class="auth-error">{{ error }}</p>

      <button type="submit" class="primary-btn auth-submit" :disabled="submitting">
        {{ submitting ? '登录中…' : '登录' }}
      </button>
    </form>

    <p class="auth-switch">还没有账号？<RouterLink to="/register">注册</RouterLink></p>
  </AuthShell>
</template>
