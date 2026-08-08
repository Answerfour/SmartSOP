<script setup>
/**
 * 视频面板
 * 接收 WebRTC 远程视频流，显示连接状态、工位覆盖层、SOP 状态面板
 * 提供截图与全屏控制
 */
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { CONFIG } from '@/config'
import { useWebRTC } from '@/composables/useWebRTC'
import SopStatePanel from '@/components/SopStatePanel.vue'

const rtc = useWebRTC()

const videoEl = ref(null)
const videoContainer = ref(null)

/** 视频流就绪（由 useWebRTC 派发） */
function onStreamReady(event) {
  const stream = event.detail
  const video = videoEl.value
  if (!video) return
  video.srcObject = stream
  video.play().catch((e) => console.warn('[WebRTC] play() error:', e))
}

// 连接断开时清空画面
watch(
  () => rtc.state.streamActive,
  (active) => {
    if (!active && videoEl.value) {
      videoEl.value.srcObject = null
    }
  }
)

onMounted(() => {
  window.addEventListener('smartsop:video-stream', onStreamReady)
})

onUnmounted(() => {
  window.removeEventListener('smartsop:video-stream', onStreamReady)
})

/** 截图下载 */
function handleScreenshot() {
  rtc.takeScreenshot(videoEl.value)
}

/** 全屏切换 */
function handleFullscreen() {
  if (document.fullscreenElement) {
    document.exitFullscreen()
  } else {
    videoContainer.value?.requestFullscreen?.()
  }
}
</script>

<template>
  <section class="video-section">
    <div class="section-header">
      <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor"
           stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <polygon points="23 7 16 12 23 17 23 7"/>
        <rect x="1" y="5" width="15" height="14" rx="2" ry="2"/>
      </svg>
      实时监控画面
      <span v-if="rtc.state.streamActive" class="live-tag">● LIVE</span>
    </div>

    <div ref="videoContainer" class="video-container">
      <video ref="videoEl" class="video-remote"
             :class="{ active: rtc.state.streamActive }"
             autoplay playsinline muted></video>

      <div v-if="!rtc.state.streamActive" class="video-placeholder">
        <svg viewBox="0 0 24 24" width="48" height="48" fill="none" stroke="currentColor"
             stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <polygon points="23 7 16 12 23 17 23 7"/>
          <rect x="1" y="5" width="15" height="14" rx="2" ry="2"/>
        </svg>
        <p>等待视频流接入</p>
        <span class="placeholder-hint">启动引擎后将自动连接后端视频流</span>
      </div>

      <div class="video-overlay">
        <span class="overlay-info">工位: {{ CONFIG.system.station }}</span>
      </div>

      <div class="rtc-status">
        <span :class="['rtc-status-dot', 'rtc-' + rtc.state.status]"></span>
        <span>{{ rtc.state.statusText }}</span>
      </div>

      <SopStatePanel />
    </div>

    <div class="video-controls">
      <button class="ctrl-btn" title="截图" @click="handleScreenshot">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor"
             stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/>
          <circle cx="12" cy="13" r="4"/>
        </svg>
      </button>
      <button class="ctrl-btn" title="全屏" @click="handleFullscreen">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor"
             stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/>
        </svg>
      </button>
      <span class="ctrl-spacer"></span>
    </div>
  </section>
</template>
