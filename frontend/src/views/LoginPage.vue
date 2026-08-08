<script setup>
/**
 * 登录页
 * 本地账号验证 + 错误次数锁定策略（CONFIG.login）
 */
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { CONFIG } from '@/config'

const auth = useAuthStore()

const username = ref('')
const password = ref('')

// 锁定倒计时刷新（每秒触发一次响应式更新）
const now = ref(Date.now())
let lockTimer = null
onMounted(() => {
  lockTimer = setInterval(() => (now.value = Date.now()), 1000)
})
onUnmounted(() => clearInterval(lockTimer))

const isLocked = computed(() => now.value < auth.lockedUntil)
const lockRemain = computed(() => Math.max(0, Math.ceil((auth.lockedUntil - now.value) / 1000)))

function handleSubmit() {
  if (isLocked.value || !username.value || !password.value) return
  auth.login(username.value.trim(), password.value)
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <div class="login-logo">
        <svg viewBox="0 0 24 24" width="36" height="36" fill="none" stroke="currentColor"
             stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 2L2 7l10 5 10-5-10-5z"/>
          <path d="M2 17l10 5 10-5"/>
          <path d="M2 12l10 5 10-5"/>
        </svg>
      </div>
      <h1 class="login-title">{{ CONFIG.system.title }}</h1>
      <p class="login-subtitle">请登录以进入作业监控界面</p>

      <form class="login-form" @submit.prevent="handleSubmit">
        <div class="login-field">
          <label for="loginUsername">用户名</label>
          <input id="loginUsername" v-model.trim="username" type="text"
                 placeholder="请输入用户名" autocomplete="username"
                 :disabled="isLocked" />
        </div>
        <div class="login-field">
          <label for="loginPassword">密码</label>
          <input id="loginPassword" v-model="password" type="password"
                 placeholder="请输入密码" autocomplete="current-password"
                 :disabled="isLocked" />
        </div>

        <div v-if="auth.loginError" class="login-error">{{ auth.loginError }}</div>
        <div v-if="isLocked" class="login-lock-tip">账号已锁定，请 {{ lockRemain }} 秒后重试</div>

        <button type="submit" class="login-btn" :disabled="isLocked || !username || !password">
          登 录
        </button>
      </form>

      <div v-if="CONFIG.login.showHint" class="login-hint">
        <div class="login-hint-title">测试账号</div>
        <div v-for="acc in CONFIG.accounts" :key="acc.username" class="login-hint-row">
          <span class="hint-user">{{ acc.username }}</span>
          <span class="hint-pass">{{ acc.password }}</span>
          <span class="hint-role">{{ acc.displayName }}（{{ acc.role }}）</span>
        </div>
      </div>
    </div>
  </div>
</template>
