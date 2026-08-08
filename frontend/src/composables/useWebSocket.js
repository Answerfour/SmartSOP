/**
 * WebSocket 状态同步 Composable（模块级单例）
 * 接收后端 SOP 状态推送，分发到 SOP store。
 * 消息类型：connected / state_change / ai_result / score_update / task_complete
 */
import { reactive } from 'vue'
import { CONFIG } from '@/config'
import { useSopStore } from '@/stores/sop'

const VIDEO_CFG = CONFIG.video

// ===== 模块级共享状态 =====
let stateWs = null
let currentSessionId = 'default'
let reconnectTimer = null
let stoppedManually = false

const state = reactive({
  status: 'disconnected',   // disconnected | connected | error
  statusText: '未连接',
})

function setStatus(status, text) {
  state.status = status
  state.statusText = text
}

/** 处理后端推送消息 */
function handleMessage(msg) {
  const sop = useSopStore()
  switch (msg.type) {
    case 'connected':
      setStatus('connected', '已连接')
      break
    case 'state_change':
      console.log(`[WS] 状态: ${msg.prev_state} → ${msg.state}`)
      sop.updateSopState(msg.state, msg.prev_state)
      break
    case 'ai_result':
      sop.updateAiInfo(msg.data)
      break
    case 'score_update':
      sop.updateAiInfo({ score: msg.score, reason: msg.reason })
      break
    case 'task_complete':
      sop.completeTask()
      break
  }
}

export function useWebSocket() {
  /**
   * 连接状态推送 WebSocket
   * @param {string} sid 会话 ID
   */
  function connect(sid) {
    currentSessionId = sid || currentSessionId
    stoppedManually = false
    const wsUrl = `${VIDEO_CFG.wsUrl}/${currentSessionId}`
    console.log('[WS] 连接状态推送:', wsUrl)

    try {
      stateWs = new WebSocket(wsUrl)

      stateWs.onopen = () => {
        console.log('[WS] 已连接')
        setStatus('connected', '已连接')
      }

      stateWs.onmessage = (event) => {
        try {
          handleMessage(JSON.parse(event.data))
        } catch (e) {
          console.warn('[WS] 消息解析失败:', e)
        }
      }

      stateWs.onerror = (e) => {
        console.error('[WS] 异常:', e)
        setStatus('error', '异常')
      }

      stateWs.onclose = () => {
        console.log('[WS] 已断开')
        setStatus('disconnected', '已断开')
        // 5 秒自动重连（手动停止时不重连）
        if (!stoppedManually) {
          clearTimeout(reconnectTimer)
          reconnectTimer = setTimeout(() => {
            connect(currentSessionId)
          }, 5000)
        }
      }
    } catch (err) {
      console.error('[WS] 连接失败:', err)
      setStatus('error', '连接失败')
    }
  }

  /** 手动关闭连接（不触发自动重连） */
  function stop() {
    stoppedManually = true
    clearTimeout(reconnectTimer)
    if (stateWs) {
      stateWs.onclose = null
      stateWs.close()
      stateWs = null
    }
  }

  return { state, connect, stop }
}
