<script setup lang="ts">
defineProps<{ hint?: string }>()
</script>

<template>
  <div class="auth-page">
    <div class="auth-card">
      <div class="auth-brand">
        <span class="brand-mark">校</span>
        <div>
          <h1>校园助手</h1>
          <p>{{ hint || '校园公众号知识库问答' }}</p>
        </div>
      </div>
      <slot />
    </div>
  </div>
</template>

<style scoped>
.auth-page {
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: 24px;
  background:
    radial-gradient(900px 420px at 50% -10%, var(--brand-glow), transparent 70%),
    var(--bg);
}

.auth-card {
  width: min(420px, 100%);
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 18px;
  padding: 28px;
  box-shadow: var(--shadow-lg);
}

.auth-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 24px;
}

.brand-mark {
  width: 44px;
  height: 44px;
  border-radius: 13px;
  display: grid;
  place-items: center;
  background: var(--brand);
  color: #fff;
  font-weight: 700;
  font-size: 20px;
}

.auth-brand h1 {
  margin: 0;
  font-size: 19px;
  color: var(--text-strong);
}

.auth-brand p {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--text-muted);
}
</style>

<style>
.auth-card .auth-form {
  display: flex;
  flex-direction: column;
}

.auth-card .auth-label {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-strong);
  margin: 0 0 8px;
}

.auth-card .auth-label + .auth-input {
  margin-bottom: 16px;
}

.auth-card .auth-input {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
  font: inherit;
  background: var(--bg);
  color: var(--text-strong);
  outline: none;
}

.auth-card .auth-input:focus {
  border-color: var(--brand);
  box-shadow: 0 0 0 3px var(--brand-soft);
}

.auth-card .auth-hint {
  margin: -6px 0 16px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}

.auth-card .auth-error {
  margin: 0 0 12px;
  padding: 8px 10px;
  border-radius: 9px;
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 12.5px;
  line-height: 1.5;
}

.auth-card .auth-submit {
  width: 100%;
  margin-top: 4px;
}

.auth-card .auth-switch {
  margin: 16px 0 0;
  text-align: center;
  font-size: 12.5px;
  color: var(--text-muted);
}

.auth-card .auth-switch a {
  color: var(--brand-strong);
  text-decoration: none;
  font-weight: 600;
}

.auth-card .auth-switch a:hover {
  text-decoration: underline;
}
</style>
