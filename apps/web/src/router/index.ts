import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const ChatView = () => import('../views/ChatView.vue')
const LoginView = () => import('../views/LoginView.vue')
const RegisterView = () => import('../views/RegisterView.vue')

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'chat', component: ChatView },
    { path: '/login', name: 'login', component: LoginView, meta: { public: true } },
    { path: '/register', name: 'register', component: RegisterView, meta: { public: true } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()

  if (to.meta.public) {
    if (auth.token && to.name !== 'chat') return { name: 'chat' }
    return true
  }

  if (!auth.token) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (!(await auth.restore())) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  return true
})
