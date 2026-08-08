<script setup>
/**
 * 顶部导航栏
 * 系统标题 / 引擎运行状态 / WebSocket 状态 / 实时时钟 / 用户信息
 */
import { computed } from 'vue'
import { CONFIG } from '@/config'
import { useClock } from '@/composables/useClock'
import { useEngineStore } from '@/stores/engine'
import { useAuthStore } from '@/stores/auth'
import { useWebSocket } from '@/composables/useWebSocket'

const emit = defineEmits(['logout'])

const engine = useEngineStore()
const auth = useAuthStore()
const { currentTime } = useClock()
const ws = useWebSocket()

const wsClass = computed(() => {
  if (ws.state.status === 'connected') return 'ws-connected'
  if (ws.state.status === 'error') return 'ws-error'
  return ''
})

function handleLogout() {
  if (confirm('确定退出登录吗？')) emit('logout')
}
</script>

<template>
  <header class="header">
    <div class="header-left">
      <span class="logo-icon">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor"
             stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 2L2 7l10 5 10-5-10-5z"/>
          <path d="M2 17l10 5 10-5"/>
          <path d="M2 12l10 5 10-5"/>
        </svg>
      </span>
      <span class="header-title">{{ CONFIG.system.title }}</span>
    </div>

    <div class="header-right">
      <div class="status-badge">
        <span class="status-dot"
              :style="{ background: engine.running ? 'var(--success)' : 'var(--text-muted)', animation: engine.running ? '' : 'none' }"></span>
        {{ engine.running ? '引擎运行中' : '系统就绪' }}
      </div>

      <div :class="['ws-status', wsClass]">
        <span class="ws-status-dot"></span>
        <span>推送 {{ ws.state.statusText }}</span>
      </div>

      <span class="header-time">{{ currentTime }}</span>

      <div class="header-user">
        <span class="header-user-name">{{ auth.user?.displayName }}</span>
        <button class="logout-btn" @click="handleLogout">退出</button>
      </div>
    </div>
  </header>
</template>
