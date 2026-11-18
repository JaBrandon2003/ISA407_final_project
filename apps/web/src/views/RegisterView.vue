<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AuthShell from '../components/AuthShell.vue'
import { apiError } from '../api/client'
import { sendCode as apiSendCode } from '../api/auth'
import { useAuthStore } from '../stores/auth'

const STUDENT_EMAIL_RE = /^[a-z]+\.[a-z]+\d+@student\.xjtlu\.edu\.cn$/i
const EMAIL_HINT = '格式为 Firstname.Lastname + 任意数字后缀，例如 Letian.Lyu26@student.xjtlu.edu.cn'

const auth = useAuthStore()
const router = useRouter()

const email = ref('')
const code = ref('')
const password = ref('')
const confirm = ref('')
const error = ref('')
const submitting = ref(false)

const sending = ref(false)
const countdown = ref(0)
const codeSent = ref(false)
let timer: ReturnType<typeof setInterval> | null = null

const emailValid = computed(() => STUDENT_EMAIL_RE.test(email.value.trim()))
const sendDisabled = computed(() => sending.value || countdown.value > 0 || !emailValid.value)

function stopTimer(): void {
  if (timer !== null) {
    clearInterval(timer)
    timer = null
  }
}

function startCountdown(seconds: number): void {
  stopTimer()
  countdown.value = Math.max(0, Math.floor(seconds))
  timer = setInterval(() => {
    countdown.value = Math.max(0, countdown.value - 1)
    if (countdown.value === 0) stopTimer()
  }, 1000)
}

async function requestCode(): Promise<void> {
  if (sending.value || countdown.value > 0) return
  error.value = ''
  if (!emailValid.value) {
    error.value = `请使用西交利物浦学生邮箱：${EMAIL_HINT}`
    return
  }
  sending.value = true
  try {
    const result = await apiSendCode(email.value.trim())
    codeSent.value = true
    startCountdown(result.cooldown || 60)
  } catch (err) {
    error.value = apiError(err)
  } finally {
    sending.value = false
  }
}

async function submit(): Promise<void> {
  if (submitting.value) return
  error.value = ''
  const account = email.value.trim()

  if (!STUDENT_EMAIL_RE.test(account)) {
    error.value = `请使用西交利物浦学生邮箱：${EMAIL_HINT}`
    return
  }
  if (!/^\d{6}$/.test(code.value.trim())) {
    error.value = '请输入 6 位邮箱验证码'
    return
  }
  if (password.value.length < 8) {
    error.value = '密码至少 8 位'
    return
  }
  if (password.value !== confirm.value) {
    error.value = '两次输入的密码不一致'
    return
  }

  submitting.value = true
  try {
    await auth.register(account, password.value, code.value.trim())
    await router.replace('/')
  } catch (err) {
    error.value = apiError(err)
  } finally {
    submitting.value = false
  }
}

onUnmounted(stopTimer)
</script>

<template>
  <AuthShell hint="使用西浦学生邮箱注册">
    <form class="auth-form" @submit.prevent="submit">
      <label class="auth-label" for="email">学生邮箱</label>
      <div class="code-row">
        <input
          id="email"
          v-model="email"
          class="auth-input"
          type="email"
          placeholder="请输入西浦学生邮箱"
          autocomplete="username"
        />
        <button
          type="button"
          class="code-btn"
          :disabled="sendDisabled"
          @click="requestCode"
        >
          {{ sending ? '发送中…' : countdown > 0 ? `${countdown}s 后重发` : '获取验证码' }}
        </button>
      </div>
      <p class="auth-hint">
        {{ codeSent ? '验证码已发送，请查收学生邮箱（含垃圾邮件），10 分钟内有效。' : EMAIL_HINT }}
      </p>

      <label class="auth-label" for="code">邮箱验证码</label>
      <input
        id="code"
        v-model="code"
        class="auth-input"
        type="text"
        inputmode="numeric"
        maxlength="6"
        placeholder="6 位数字验证码"
        autocomplete="one-time-code"
      />

      <label class="auth-label" for="password">密码</label>
      <input
        id="password"
        v-model="password"
        class="auth-input"
        type="password"
        placeholder="至少 8 位"
        autocomplete="new-password"
      />

      <label class="auth-label" for="confirm">确认密码</label>
      <input
        id="confirm"
        v-model="confirm"
        class="auth-input"
        type="password"
        placeholder="再次输入密码"
        autocomplete="new-password"
      />

      <p v-if="error" class="auth-error">{{ error }}</p>

      <button type="submit" class="primary-btn auth-submit" :disabled="submitting">
        {{ submitting ? '注册中…' : '注册并登录' }}
      </button>
    </form>

    <p class="auth-switch">已有账号？<RouterLink to="/login">登录</RouterLink></p>
  </AuthShell>
</template>

<style scoped>
.code-row {
  display: flex;
  gap: 8px;
  align-items: stretch;
  margin-bottom: 16px;
}

.code-row .auth-input {
  flex: 1 1 auto;
  min-width: 0;
}

.code-btn {
  flex: 0 0 auto;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--bg-soft);
  color: var(--text-strong);
  font: inherit;
  font-size: 12.5px;
  padding: 0 12px;
  white-space: nowrap;
  cursor: pointer;
}

.code-btn:hover:not(:disabled) {
  border-color: var(--brand);
  color: var(--brand-strong);
}

.code-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
</style>
