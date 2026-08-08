/**
 * 引擎控制状态管理（Pinia）
 * 封装引擎启动/停止/轮询逻辑，协调 WebSocket 与 WebRTC 连接
 */
import { defineStore } from 'pinia'
import { CONFIG } from '@/config'
import { apiEnabled, getSession, engineStart, engineStop, engineStatus } from '@/api'
import { useSopStore } from '@/stores/sop'
import { useWebSocket } from '@/composables/useWebSocket'
import { useWebRTC } from '@/composables/useWebRTC'

const VIDEO_CFG = CONFIG.video

/** 兼容 {data: {...}} 与扁平 {...} 两种响应格式 */
function unwrap(resp) {
  return (resp && resp.data) || resp || {}
}

export const useEngineStore = defineStore('engine', {
  state: () => ({
    engineState: 'idle',      // idle | running | stopping | error
    sessionId: 'default',     // 后端会话 ID
    engineSessionId: '',      // 引擎返回的会话 ID
    videoPath: '',            // 引擎正在播放的视频文件
    engineError: '',          // 引擎错误信息
    loop: true,               // 循环播放选项
    realtime: true,           // 实时模式选项
    polling: false,           // 是否正在轮询引擎状态
    // 全局加载提示
    isLoading: false,
    loadingText: '',
    initialized: false,
  }),

  getters: {
    running: (state) => state.engineState === 'running',
    canStart: (state) => state.engineState === 'idle' || state.engineState === 'error',
    canStop: (state) => state.engineState === 'running',
    /** 引擎状态徽章文本 */
    stateText: (state) => {
      switch (state.engineState) {
        case 'running': return '运行中'
        case 'stopping': return '停止中'
        case 'error': return '错误'
        default: return '待机'
      }
    },
    /** 视频文件名（去掉路径） */
    videoName: (state) => (state.videoPath ? state.videoPath.split(/[\\/]/).pop() : ''),
  },

  actions: {
    showLoading(text) {
      this.loadingText = text || '加载中...'
      this.isLoading = true
    },
    hideLoading() {
      this.isLoading = false
    },

    /**
     * 应用初始化：获取会话 → 连接 WebSocket → 检查引擎状态
     * 由主界面挂载时调用一次
     */
    async init() {
      if (this.initialized) return
      this.initialized = true

      if (apiEnabled) {
        try {
          const resp = await getSession()
          const data = unwrap(resp)
          if (data.session_id) {
            this.sessionId = data.session_id
            console.log('[Session] 后端 session_id:', this.sessionId)
          }
        } catch (e) {
          console.warn('[Session] 获取失败:', e.message)
        }
      }

      // 连接 WebSocket（即使引擎未运行也保持连接）
      if (VIDEO_CFG.wsUrl) {
        const ws = useWebSocket()
        ws.connect(this.sessionId)
      }

      // 检查引擎状态
      await this.pollStatus()
      console.log('[App] 初始化完成')
    },

    /** 启动引擎 */
    async startEngine() {
      if (!apiEnabled) {
        alert('未配置后端 API 地址')
        return
      }

      this.showLoading('正在启动引擎...')

      try {
        const result = await engineStart({ loop: this.loop, realtime: this.realtime })
        const data = unwrap(result)
        if (data.session_id || data.status) {
          this.engineSessionId = data.session_id || this.sessionId
          this.sessionId = this.engineSessionId
          console.log('[Engine] 启动成功:', data)

          const sop = useSopStore()
          // 重置工序状态（新一次作业）
          sop.resetProcessState()

          // 更新 session 并重新连接 WebSocket
          if (VIDEO_CFG.wsUrl) {
            const ws = useWebSocket()
            ws.stop()
            ws.connect(this.sessionId)
          }

          // 自动连接 WebRTC（延迟 2 秒等引擎初始化）
          if (VIDEO_CFG.signalingUrl) {
            setTimeout(() => {
              const rtc = useWebRTC()
              rtc.connect(this.sessionId).catch((e) => {
                console.warn('[WebRTC] 自动连接失败:', e.message)
              })
            }, 2000)
          }
        }

        this.engineState = 'running'
        this.startPolling()
      } catch (err) {
        console.error('[Engine] 启动失败:', err)
        alert(`引擎启动失败: ${err.message}`)
      }

      this.hideLoading()
    },

    /** 停止引擎 */
    async stopEngine() {
      if (!apiEnabled) return

      this.showLoading('正在停止引擎...')

      try {
        await engineStop()
        console.log('[Engine] 已停止')
      } catch (err) {
        console.warn('[Engine] 停止请求失败:', err.message)
      }

      this.engineState = 'idle'
      this.stopPolling()
      useWebRTC().stop(this.sessionId)

      // 重置工序状态
      useSopStore().resetProcessState()
      this.hideLoading()
    },

    /** 启动 3 秒轮询 */
    startPolling() {
      this.stopPolling()
      this.polling = true
      this._pollTimer = setInterval(() => this.pollStatus(), 3000)
    },

    /** 停止轮询 */
    stopPolling() {
      if (this._pollTimer) {
        clearInterval(this._pollTimer)
        this._pollTimer = null
      }
      this.polling = false
    },

    /** 轮询引擎状态，检测到运行中且 WebRTC 未连接时自动连接 */
    async pollStatus() {
      if (!apiEnabled) return
      try {
        const resp = await engineStatus()
        const data = unwrap(resp)
        const state = data.state || 'idle'

        if (state === 'running') {
          this.engineState = 'running'
          this.engineSessionId = data.session_id || ''
          if (this.engineSessionId) this.sessionId = this.engineSessionId
          if (!this.polling) this.startPolling()

          // 引擎已在运行但 WebRTC 未连接 → 自动连接
          const rtc = useWebRTC()
          if (!rtc.isConnected() && VIDEO_CFG.signalingUrl) {
            console.log('[Engine] 检测到引擎已运行，自动连接 WebRTC...')
            rtc.connect(this.sessionId).catch((e) => {
              console.warn('[WebRTC] 自动连接失败:', e.message)
            })
          }
        } else if (state === 'stopping') {
          this.engineState = 'stopping'
        } else {
          this.engineState = 'idle'
          this.stopPolling()
        }

        this.engineError = data.error || ''
        if (data.video) this.videoPath = data.video
      } catch {
        // 静默失败
      }
    },
  },
})
