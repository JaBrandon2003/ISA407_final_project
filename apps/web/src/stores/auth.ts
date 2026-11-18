import { ref } from 'vue'
import { defineStore } from 'pinia'
import { getToken, setToken } from '../api/client'
import {
  fetchMe,
  login as apiLogin,
  register as apiRegister,
  type AuthResult,
  type AuthUser,
} from '../api/auth'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(getToken())
  const user = ref<AuthUser | null>(null)
  const loading = ref(false)

  function apply(result: AuthResult): void {
    setToken(result.token)
    token.value = result.token
    user.value = result.user
  }

  async function login(email: string, password: string): Promise<void> {
    apply(await apiLogin(email, password))
  }

  async function register(email: string, password: string, code: string): Promise<void> {
    apply(await apiRegister(email, password, code))
  }

  /** 刷新页面后用本地 token 恢复用户信息；失败即视为未登录。 */
  async function restore(): Promise<boolean> {
    if (!token.value) return false
    if (user.value) return true
    loading.value = true
    try {
      user.value = await fetchMe()
      return true
    } catch {
      clear()
      return false
    } finally {
      loading.value = false
    }
  }

  function clear(): void {
    setToken('')
    token.value = ''
    user.value = null
  }

  function logout(): void {
    clear()
    // 整页跳转，确保上一个账号的内存状态（会话列表、消息缓存）被彻底清空
    window.location.replace('/login')
  }

  return { token, user, loading, login, register, restore, logout }
})
