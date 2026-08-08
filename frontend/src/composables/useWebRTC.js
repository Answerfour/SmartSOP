/**
 * WebRTC 视频流 Composable（模块级单例）
 * 通过 REST 信令与后端协商，接收 recvonly 视频流。
 * 状态在多个组件间共享（视频面板 / 引擎轮询自动重连）。
 */
import { reactive } from 'vue'
import { CONFIG } from '@/config'

const VIDEO_CFG = CONFIG.video

// ===== 模块级共享状态 =====
let peerConnection = null

const state = reactive({
  status: 'disconnected',   // disconnected | connecting | connected | error
  statusText: '未连接',
  streamActive: false,
})

/** 设置连接状态 */
function setStatus(status, text) {
  state.status = status
  state.statusText = text
}

export function useWebRTC() {
  /**
   * 连接后端 WebRTC 视频流
   * @param {string} sid 会话 ID
   */
  async function connect(sid) {
    try {
      setStatus('connecting', '正在连接后端视频流...')
      peerConnection = new RTCPeerConnection({ iceServers: VIDEO_CFG.iceServers })

      // 添加 recvonly transceiver 以便接收后端视频流
      peerConnection.addTransceiver('video', { direction: 'recvonly' })

      // 视频流接入回调（派发自定义事件，由视频面板组件监听挂载到 <video>）
      function onVideoStreamReady(stream) {
        state.streamActive = true
        setStatus('connected', '后端视频流已接入')
        window.dispatchEvent(new CustomEvent('smartsop:video-stream', { detail: stream }))
        console.log('[WebRTC] 视频流已接入')
      }

      // 方法1: ontrack 事件（标准方式）
      peerConnection.ontrack = (event) => {
        console.log('[WebRTC] ontrack 触发:', event.track.kind, event.streams.length)
        if (event.streams && event.streams[0]) {
          onVideoStreamReady(event.streams[0])
        } else {
          // 无 stream 时手动创建
          onVideoStreamReady(new MediaStream([event.track]))
        }
      }

      peerConnection.onconnectionstatechange = () => {
        const s = peerConnection.connectionState
        console.log('[WebRTC] connectionState:', s)
        if (s === 'connected') {
          setStatus('connected', 'WebRTC 已连接')
          // 方法2: ontrack 未触发时，从 receiver 手动提取 track
          if (!state.streamActive) {
            const receivers = peerConnection.getReceivers()
            const videoReceiver = receivers.find((r) => r.track && r.track.kind === 'video')
            if (videoReceiver && videoReceiver.track.readyState === 'live') {
              console.log('[WebRTC] ontrack 未触发，从 receiver 手动提取 track')
              onVideoStreamReady(new MediaStream([videoReceiver.track]))
            } else {
              // 等待 track 变为 live（有些浏览器延迟触发），500ms 间隔，最多 10 秒
              const checkInterval = setInterval(() => {
                if (state.streamActive) {
                  clearInterval(checkInterval)
                  return
                }
                const vr = peerConnection
                  ? peerConnection.getReceivers().find((r) => r.track && r.track.kind === 'video')
                  : null
                if (vr && vr.track.readyState === 'live') {
                  clearInterval(checkInterval)
                  console.log('[WebRTC] track 延迟就绪，手动提取')
                  onVideoStreamReady(new MediaStream([vr.track]))
                }
              }, 500)
              setTimeout(() => clearInterval(checkInterval), 10000)
            }
          }
        }
        if (s === 'disconnected') setStatus('disconnected', 'WebRTC 已断开')
        if (s === 'failed') setStatus('error', 'WebRTC 连接失败')
      }

      const offer = await peerConnection.createOffer()
      await peerConnection.setLocalDescription(offer)

      setStatus('connecting', '正在与后端协商...')
      const resp = await fetch(`${VIDEO_CFG.signalingUrl}/webrtc/offer`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sid, sdp: offer.sdp, type: 'offer' }),
      })

      if (!resp.ok) throw new Error(`信令请求失败: HTTP ${resp.status}`)
      const answerData = await resp.json()

      console.log('[WebRTC] Answer type:', answerData.type, 'SDP长度:', answerData.sdp.length)

      await peerConnection.setRemoteDescription(
        new RTCSessionDescription({ sdp: answerData.sdp, type: answerData.type })
      )

      peerConnection.onicecandidate = async (event) => {
        if (event.candidate) {
          try {
            await fetch(`${VIDEO_CFG.signalingUrl}/webrtc/ice-candidate`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ session_id: sid, candidate: event.candidate.toJSON() }),
            })
          } catch (e) {
            console.warn('[WebRTC] ICE candidate 发送失败:', e)
          }
        }
      }
    } catch (err) {
      console.error('[WebRTC] 连接失败:', err)
      setStatus('error', `连接失败: ${err.message}`)
      // 清理失败的 peerConnection，让引擎轮询可以自动重试
      if (peerConnection) {
        peerConnection.close()
        peerConnection = null
      }
      throw err
    }
  }

  /**
   * 停止 WebRTC 连接并通知后端关闭
   * @param {string} sid 会话 ID
   */
  function stop(sid) {
    if (peerConnection) {
      peerConnection.close()
      peerConnection = null
    }
    // 通知后端关闭旧连接，避免下次 offer 命中 closed 状态
    if (sid && VIDEO_CFG.signalingUrl) {
      fetch(`${VIDEO_CFG.signalingUrl}/webrtc/close/${sid}`, { method: 'POST' }).catch(() => {})
    }
    state.streamActive = false
    setStatus('disconnected', '已断开')
  }

  /** 是否存在活跃的 peerConnection（用于引擎轮询判断是否需要自动连接） */
  function isConnected() {
    return !!peerConnection
  }

  /**
   * 视频截图并下载 PNG
   * @param {HTMLVideoElement} videoEl
   */
  function takeScreenshot(videoEl) {
    if (!videoEl || !videoEl.srcObject) return
    const canvas = document.createElement('canvas')
    canvas.width = videoEl.videoWidth
    canvas.height = videoEl.videoHeight
    canvas.getContext('2d').drawImage(videoEl, 0, 0)
    const link = document.createElement('a')
    link.download = `screenshot_${Date.now()}.png`
    link.href = canvas.toDataURL('image/png')
    link.click()
  }

  return { state, connect, stop, isConnected, takeScreenshot }
}
