import { createApp } from 'vue'
import { createPinia } from 'pinia'
import './style.css'
import App from './App.vue'
import { router } from './router'
import { onUnauthorized, setToken } from './api/client'

const app = createApp(App)

app.use(createPinia())
app.use(router)

onUnauthorized(() => {
  setToken('')
  const current = router.currentRoute.value
  if (current.name === 'login') return
  void router.push({ name: 'login', query: { redirect: current.fullPath } })
})

app.mount('#app')
