<script setup>
/**
 * 主界面视图
 * 布局：顶部导航 / 主内容区（视频 + 右侧面板） / 底部进度条
 * 挂载时初始化引擎（获取 session → 连接 WebSocket → 检查引擎状态）
 */
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { useEngineStore } from '@/stores/engine'
import { useSopStore } from '@/stores/sop'
import { useAuthStore } from '@/stores/auth'
import { useWebSocket } from '@/composables/useWebSocket'
import { useWebRTC } from '@/composables/useWebRTC'
import AppHeader from '@/components/AppHeader.vue'
import VideoPanel from '@/components/VideoPanel.vue'
import EngineControlPanel from '@/components/EngineControlPanel.vue'
import ProcessListPanel from '@/components/ProcessListPanel.vue'
import ProgressFooter from '@/components/ProgressFooter.vue'
import ScoreModal from '@/components/ScoreModal.vue'
import LoadingOverlay from '@/components/LoadingOverlay.vue'

const engine = useEngineStore()
const sop = useSopStore()
const auth = useAuthStore()

// 评分弹层：任务完成后自动弹出，也可手动打开
const showScoreModal = ref(false)

watch(
  () => sop.taskCompleted,
  (done) => {
    if (done) showScoreModal.value = true
  }
)

onMounted(() => {
  engine.init()
})

onUnmounted(() => {
  engine.stopPolling()
  useWebSocket().stop()
  useWebRTC().stop(engine.sessionId)
})

/** 退出登录：清理连接并重置状态 */
function handleLogout() {
  engine.stopPolling()
  useWebSocket().stop()
  useWebRTC().stop(engine.sessionId)
  sop.resetProcessState()
  engine.initialized = false
  auth.logout()
}
</script>

<template>
  <div class="app-main fade-in">
    <AppHeader @logout="handleLogout" />

    <main class="main-content">
      <VideoPanel />

      <section class="process-section">
        <EngineControlPanel />
        <ProcessListPanel />
      </section>
    </main>

    <ProgressFooter />

    <!-- 评分按钮（有评分数据时常驻显示） -->
    <button v-if="sop.latestScore && !showScoreModal" class="score-fab"
            @click="showScoreModal = true">
      ⭐ {{ sop.latestScore.score }} 分
    </button>

    <ScoreModal v-if="showScoreModal" @close="showScoreModal = false" />
    <LoadingOverlay />
  </div>
</template>
