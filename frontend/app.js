/**
 * 工序流程检测系统 — 前端主逻辑
 * 无登录/开工页，直接进入主界面，通过后端 API 控制 AI 引擎
 */

// ===== 从 CONFIG 读取配置 =====
const SERVER_CFG  = CONFIG.server;
const VIDEO_CFG   = CONFIG.video;
let   SYS_CFG     = CONFIG.system;
let   PROCESSES   = CONFIG.processes;

// ===== 引擎状态 =====
let engineRunning   = false;
let engineSessionId = '';
let enginePollTimer = null;

// ===== 工序状态 =====
let currentStep   = 0;
let timerSeconds  = 0;
let timerInterval = null;
let stepTimes     = {};

/** 重置工序状态到初始状态 */
function resetProcessState() {
  currentStep = 0;
  timerSeconds = 0;
  clearInterval(timerInterval);
  timerInterval = null;
  stepTimes = {};
  currentSopState = '待机';
  renderProcessList();
  renderProgressSteps();
  updateProgress();
  // 重置 SOP 状态徽章
  const $badge = document.getElementById('sopStateBadge');
  const $text  = document.getElementById('sopStateText');
  const $info  = document.getElementById('sopAiInfo');
  if ($badge) { $badge.className = 'sop-state-badge state-idle'; }
  if ($text)  { $text.textContent = '待机'; }
  if ($info)  { $info.textContent = ''; }
}

// ===== WebRTC 状态 =====
let peerConnection = null;

// ===== WebSocket 状态 =====
let stateWs        = null;
let currentSopState = '待机';
let sessionId       = 'default';

// ===== DOM 引用 =====
const $appMain            = document.getElementById("appMain");
const $headerTitle        = document.getElementById("headerTitle");
const $currentTime        = document.getElementById("currentTime");
const $videoRemote        = document.getElementById("videoRemote");
const $videoPlaceholder   = document.getElementById("videoPlaceholder");
const $rtcStatusDot       = document.getElementById("rtcStatusDot");
const $rtcStatusText      = document.getElementById("rtcStatusText");
const $processList        = document.getElementById("processList");
const $processCount       = document.getElementById("processCount");
const $progressBarFill    = document.getElementById("progressBarFill");
const $progressPercentage = document.getElementById("progressPercentage");
const $progressSteps      = document.getElementById("progressSteps");
const $overlayStation     = document.getElementById("overlayStation");
const $btnEngineStart     = document.getElementById("btnEngineStart");
const $btnEngineStop      = document.getElementById("btnEngineStop");
const $engineStatusBadge  = document.getElementById("engineStatusBadge");
const $engineStateText    = document.getElementById("engineStateText");
const $engineSessionId    = document.getElementById("engineSessionId");
const $engineVideoInfo    = document.getElementById("engineVideoInfo");
const $engineErrorRow     = document.getElementById("engineErrorRow");
const $engineErrorText    = document.getElementById("engineErrorText");
const $chkLoop            = document.getElementById("chkLoop");
const $chkRealtime        = document.getElementById("chkRealtime");
const $systemStatus       = document.getElementById("systemStatus");

// ============================================================
//  API 模块
// ============================================================
const API = {
  get enabled() {
    return !!(SERVER_CFG && SERVER_CFG.baseUrl);
  },

  async request(endpoint, options = {}) {
    if (!this.enabled) throw new Error("API 未配置");
    const url = SERVER_CFG.baseUrl.replace(/\/$/, "") + endpoint;
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), SERVER_CFG.timeout || 10000);
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (SERVER_CFG.token) headers["Authorization"] = `Bearer ${SERVER_CFG.token}`;
    try {
      const resp = await fetch(url, { ...options, headers, signal: controller.signal });
      clearTimeout(timeoutId);
      if (!resp.ok) {
        const errBody = await resp.json().catch(() => ({}));
        throw new Error(errBody.message || `HTTP ${resp.status}`);
      }
      return await resp.json();
    } catch (err) {
      clearTimeout(timeoutId);
      if (err.name === "AbortError") throw new Error("请求超时");
      throw err;
    }
  },

  /** 获取会话信息 */
  async getSession() { return this.request("/session"); },

  /** 启动引擎 */
  async engineStart(opts = {}) {
    return this.request("/engine/start", {
      method: "POST",
      body: JSON.stringify({ loop: true, ...opts }),
    });
  },

  /** 停止引擎 */
  async engineStop() {
    return this.request("/engine/stop", { method: "POST" });
  },

  /** 获取引擎状态 */
  async engineStatus() {
    return this.request("/engine/status");
  },
};

// ===== Loading 工具 =====
const $globalLoading = document.getElementById("globalLoading");
const $loadingText   = document.getElementById("loadingText");

function showLoading(text) {
  if ($loadingText) $loadingText.textContent = text || "加载中...";
  if ($globalLoading) $globalLoading.classList.remove("hidden");
}

function hideLoading() {
  if ($globalLoading) $globalLoading.classList.add("hidden");
}

// ============================================================
//  初始化：直接显示主界面
// ============================================================
(async function bootstrap() {
  // 应用系统标题
  document.title = SYS_CFG.title;
  if ($headerTitle) $headerTitle.textContent = SYS_CFG.title;
  if ($overlayStation) $overlayStation.textContent = `工位: ${SYS_CFG.station}`;

  // 初始化工序列表
  renderProcessList();
  renderProgressSteps();
  updateProgress();
  updateClock();
  setInterval(updateClock, 1000);

  // 绑定事件
  bindEvents();

  // 尝试获取后端 session
  if (API.enabled) {
    try {
      const resp = await API.getSession();
      if (resp && resp.data && resp.data.session_id) {
        sessionId = resp.data.session_id;
        console.log('[Session] 后端 session_id:', sessionId);
      }
    } catch (e) {
      console.warn('[Session] 获取失败:', e.message);
    }
  }

  // 连接 WebSocket（即使引擎未运行也可以保持连接）
  if (VIDEO_CFG.wsUrl) {
    connectStateWebSocket(sessionId);
  }

  // 检查引擎状态
  await pollEngineStatus();

  console.log('[App] 初始化完成');
})();

// ============================================================
//  引擎控制
// ============================================================
async function startEngine() {
  if (!API.enabled) {
    alert('未配置后端 API 地址');
    return;
  }

  $btnEngineStart.disabled = true;
  showLoading("正在启动引擎...");

  try {
    const loop = $chkLoop ? $chkLoop.checked : true;
    const realtime = $chkRealtime ? $chkRealtime.checked : true;
    const result = await API.engineStart({ loop, realtime });

    if (result && result.data) {
      const data = result.data;
      engineSessionId = data.session_id || sessionId;
      sessionId = engineSessionId;
      console.log('[Engine] 启动成功:', data);

      // 重置工序状态（新一次作业）
      resetProcessState();

      // 更新 session 并重新连接 WebSocket
      if (VIDEO_CFG.wsUrl) {
        stopStateWebSocket();
        connectStateWebSocket(sessionId);
      }

      // 自动连接 WebRTC
      if (VIDEO_CFG.signalingUrl) {
        // 延迟 2 秒等引擎初始化
        setTimeout(() => {
          connectBackendWebRTC(sessionId).catch(e => {
            console.warn('[WebRTC] 自动连接失败:', e.message);
          });
        }, 2000);
      }
    }

    engineRunning = true;
    updateEngineUI('running');
    startEnginePolling();

  } catch (err) {
    console.error('[Engine] 启动失败:', err);
    alert(`引擎启动失败: ${err.message}`);
    $btnEngineStart.disabled = false;
  }

  hideLoading();
}

async function stopEngine() {
  if (!API.enabled) return;

  $btnEngineStop.disabled = true;
  showLoading("正在停止引擎...");

  try {
    await API.engineStop();
    console.log('[Engine] 已停止');
  } catch (err) {
    console.warn('[Engine] 停止请求失败:', err.message);
  }

  engineRunning = false;
  updateEngineUI('idle');
  stopEnginePolling();
  stopWebRTC();

  // 重置工序状态
  resetProcessState();

  $btnEngineStart.disabled = false;
  hideLoading();
}

function startEnginePolling() {
  stopEnginePolling();
  enginePollTimer = setInterval(pollEngineStatus, 3000);
}

function stopEnginePolling() {
  if (enginePollTimer) {
    clearInterval(enginePollTimer);
    enginePollTimer = null;
  }
}

async function pollEngineStatus() {
  if (!API.enabled) return;
  try {
    const resp = await API.engineStatus();
    if (resp && resp.data) {
      const data = resp.data;
      const state = data.state || 'idle';

      if (state === 'running') {
        engineRunning = true;
        engineSessionId = data.session_id || '';
        sessionId = engineSessionId;
        updateEngineUI('running');
        if (!enginePollTimer) startEnginePolling();

        // 引擎已在运行但 WebRTC 未连接 → 自动连接
        if (!peerConnection && VIDEO_CFG.signalingUrl) {
          console.log('[Engine] 检测到引擎已运行，自动连接 WebRTC...');
          connectBackendWebRTC(sessionId).catch(e => {
            console.warn('[WebRTC] 自动连接失败:', e.message);
          });
        }
      } else if (state === 'stopping') {
        updateEngineUI('stopping');
      } else {
        engineRunning = false;
        updateEngineUI('idle');
        stopEnginePolling();
        $btnEngineStart.disabled = false;
        $btnEngineStop.disabled = false;
      }

      if (data.error) {
        $engineErrorRow.style.display = 'flex';
        $engineErrorText.textContent = data.error;
      } else {
        $engineErrorRow.style.display = 'none';
      }

      if (data.video) {
        const videoName = data.video.split(/[\\/]/).pop();
        $engineVideoInfo.textContent = videoName;
      }
    }
  } catch (e) {
    // 静默失败
  }
}

function updateEngineUI(state) {
  // 更新状态徽章
  $engineStatusBadge.className = 'engine-status-badge';
  switch (state) {
    case 'running':
      $engineStatusBadge.classList.add('running');
      $engineStatusBadge.textContent = '运行中';
      $engineStateText.textContent = '运行中';
      $btnEngineStart.disabled = true;
      $btnEngineStop.disabled = false;
      // 更新系统状态徽章
      $systemStatus.querySelector('.status-dot').style.background = 'var(--success)';
      $systemStatus.childNodes[$systemStatus.childNodes.length - 1].textContent = ' 引擎运行中';
      break;
    case 'stopping':
      $engineStatusBadge.classList.add('stopping');
      $engineStatusBadge.textContent = '停止中';
      $engineStateText.textContent = '停止中';
      $btnEngineStart.disabled = true;
      $btnEngineStop.disabled = true;
      break;
    case 'error':
      $engineStatusBadge.classList.add('error');
      $engineStatusBadge.textContent = '错误';
      $engineStateText.textContent = '错误';
      $btnEngineStart.disabled = false;
      $btnEngineStop.disabled = true;
      break;
    default: // idle
      $engineStatusBadge.textContent = '待机';
      $engineStateText.textContent = '待机';
      $btnEngineStart.disabled = false;
      $btnEngineStop.disabled = true;
      $systemStatus.querySelector('.status-dot').style.background = 'var(--text-muted)';
      $systemStatus.childNodes[$systemStatus.childNodes.length - 1].textContent = ' 系统就绪';
  }

  if (engineSessionId) {
    $engineSessionId.textContent = engineSessionId;
  }
}

// ============================================================
//  WebRTC 视频模块（REST 信令）
// ============================================================
function setRtcStatus(state, text) {
  $rtcStatusDot.className = 'rtc-status-dot rtc-' + state;
  $rtcStatusText.textContent = text;
}

async function connectBackendWebRTC(sid) {
  try {
    setRtcStatus('connecting', '正在连接后端视频流...');
    peerConnection = new RTCPeerConnection({ iceServers: VIDEO_CFG.iceServers });

    // 添加 recvonly transceiver 以便接收后端视频流
    peerConnection.addTransceiver('video', { direction: 'recvonly' });

    // 视频流接入回调
    function onVideoStreamReady(stream) {
      $videoRemote.srcObject = stream;
      $videoRemote.classList.add('active');
      $videoPlaceholder.classList.add('hidden');
      $videoRemote.play().catch(e => console.warn('[WebRTC] play() error:', e));
      setRtcStatus('connected', '后端视频流已接入');
      console.log('[WebRTC] 视频流已接入, videoWidth:', $videoRemote.videoWidth);
    }

    // 方法1: ontrack 事件（标准方式）
    peerConnection.ontrack = (event) => {
      console.log('[WebRTC] ontrack 触发:', event.track.kind, event.streams.length);
      if (event.streams && event.streams[0]) {
        onVideoStreamReady(event.streams[0]);
      } else {
        // 无 stream 时手动创建
        const stream = new MediaStream([event.track]);
        onVideoStreamReady(stream);
      }
    };

    peerConnection.onconnectionstatechange = () => {
      const s = peerConnection.connectionState;
      console.log('[WebRTC] connectionState:', s);
      if (s === 'connected') {
        setRtcStatus('connected', 'WebRTC 已连接');
        // 方法2: ontrack 未触发时，从 receiver 手动提取 track
        if (!$videoRemote.srcObject) {
          const receivers = peerConnection.getReceivers();
          const videoReceiver = receivers.find(r => r.track && r.track.kind === 'video');
          if (videoReceiver && videoReceiver.track.readyState === 'live') {
            console.log('[WebRTC] ontrack 未触发，从 receiver 手动提取 track');
            const stream = new MediaStream([videoReceiver.track]);
            onVideoStreamReady(stream);
          } else {
            // 等待 track 变为 live（有些浏览器延迟触发）
            const checkInterval = setInterval(() => {
              if ($videoRemote.srcObject) { clearInterval(checkInterval); return; }
              const vr = peerConnection.getReceivers().find(r => r.track && r.track.kind === 'video');
              if (vr && vr.track.readyState === 'live') {
                clearInterval(checkInterval);
                console.log('[WebRTC] track 延迟就绪，手动提取');
                const stream = new MediaStream([vr.track]);
                onVideoStreamReady(stream);
              }
            }, 500);
            // 10秒后停止检查
            setTimeout(() => clearInterval(checkInterval), 10000);
          }
        }
      }
      if (s === 'disconnected') setRtcStatus('disconnected', 'WebRTC 已断开');
      if (s === 'failed')       setRtcStatus('error', 'WebRTC 连接失败');
    };

    const offer = await peerConnection.createOffer();
    await peerConnection.setLocalDescription(offer);

    setRtcStatus('connecting', '正在与后端协商...');
    const resp = await fetch(`${VIDEO_CFG.signalingUrl}/webrtc/offer`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sid,
        sdp: offer.sdp,
        type: 'offer',
      }),
    });

    if (!resp.ok) throw new Error(`信令请求失败: HTTP ${resp.status}`);
    const answerData = await resp.json();

    console.log('[WebRTC] Answer type:', answerData.type, 'SDP长度:', answerData.sdp.length);

    await peerConnection.setRemoteDescription(
      new RTCSessionDescription({ sdp: answerData.sdp, type: answerData.type })
    );

    peerConnection.onicecandidate = async (event) => {
      if (event.candidate) {
        try {
          await fetch(`${VIDEO_CFG.signalingUrl}/webrtc/ice-candidate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_id: sid, candidate: event.candidate.toJSON() }),
          });
        } catch (e) {
          console.warn('[WebRTC] ICE candidate 发送失败:', e);
        }
      }
    };

  } catch (err) {
    console.error('[WebRTC] 连接失败:', err);
    setRtcStatus('error', `连接失败: ${err.message}`);
    // 清理失败的 peerConnection，让 pollEngineStatus 可以自动重试
    if (peerConnection) {
      peerConnection.close();
      peerConnection = null;
    }
    throw err;
  }
}

function stopWebRTC() {
  if (peerConnection) {
    peerConnection.close();
    peerConnection = null;
  }
  // 通知后端关闭旧连接，避免下次 offer 命中 closed 状态
  if (sessionId && VIDEO_CFG.signalingUrl) {
    fetch(`${VIDEO_CFG.signalingUrl}/webrtc/close/${sessionId}`, { method: 'POST' })
      .catch(() => {}); // 静默失败
  }
  if ($videoRemote) {
    $videoRemote.srcObject = null;
    $videoRemote.classList.remove('active');
  }
  if ($videoPlaceholder) $videoPlaceholder.classList.remove('hidden');
  setRtcStatus('disconnected', '已断开');
}

function takeScreenshot() {
  const video = $videoRemote;
  if (!video || !video.classList.contains('active')) return;
  const canvas = document.createElement('canvas');
  canvas.width  = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext('2d').drawImage(video, 0, 0);
  const link = document.createElement('a');
  link.download = `screenshot_${Date.now()}.png`;
  link.href = canvas.toDataURL('image/png');
  link.click();
}

// ============================================================
//  WebSocket 状态同步模块
// ============================================================
function connectStateWebSocket(sid) {
  const wsUrl = `${VIDEO_CFG.wsUrl}/${sid}`;
  console.log('[WS] 连接状态推送:', wsUrl);

  try {
    stateWs = new WebSocket(wsUrl);

    stateWs.onopen = () => {
      console.log('[WS] 已连接');
      updateWsStatus('connected', '已连接');
    };

    stateWs.onmessage = (event) => {
      try {
        handleStateMessage(JSON.parse(event.data));
      } catch (e) {
        console.warn('[WS] 消息解析失败:', e);
      }
    };

    stateWs.onerror = (e) => {
      console.error('[WS] 异常:', e);
      updateWsStatus('error', '异常');
    };

    stateWs.onclose = () => {
      console.log('[WS] 已断开');
      updateWsStatus('disconnected', '已断开');
      // 5秒自动重连
      setTimeout(() => {
        if ($appMain) connectStateWebSocket(sessionId);
      }, 5000);
    };

  } catch (err) {
    console.error('[WS] 连接失败:', err);
    updateWsStatus('error', '连接失败');
  }
}

function stopStateWebSocket() {
  if (stateWs) {
    stateWs.onclose = null;
    stateWs.close();
    stateWs = null;
  }
}

function handleStateMessage(msg) {
  switch (msg.type) {
    case 'connected':
      updateWsStatus('connected', '已连接');
      break;
    case 'state_change':
      console.log(`[WS] 状态: ${msg.prev_state} → ${msg.state}`);
      currentSopState = msg.state;
      updateSopState(msg.state, msg.prev_state);
      // S0 状态表示新一轮开始，重置工序列表
      if (msg.state === 'S0: 劳保检查') {
        resetProcessState();
      } else {
        syncProcessFromState(msg.state);
      }
      break;
    case 'ai_result':
      updateAiInfo(msg.data);
      break;
    case 'score_update':
      updateAiInfo({ score: msg.score, reason: msg.reason });
      break;
    case 'task_complete':
      // 任务完成 → 同步到最后一个步骤（全部完成）
      currentStep = PROCESSES.length;
      renderProcessList();
      renderProgressSteps();
      updateProgress();
      clearInterval(timerInterval);
      updateSopState('S7: 完成', currentSopState);
      console.log('[WS] 任务完成，所有工序已标记完成');
      break;
  }
}

function updateSopState(state, prevState) {
  const $badge = document.getElementById('sopStateBadge');
  const $text  = document.getElementById('sopStateText');
  const $info  = document.getElementById('sopAiInfo');
  if (!$badge || !$text) return;

  // 后端发送的是中文枚举值，如 "S1: 拆卸杠杆"、"等待检测" 等
  // 去掉 "S\d: " 前缀，保留描述部分
  const displayName = state.replace(/^S\d+:\s*/, '').trim() || state;
  $text.textContent = displayName;
  currentSopState = state;

  $badge.classList.remove('state-active', 'state-complete', 'state-idle');
  if (state === 'S7: 完成' || state.includes('完成') || state === 'PASS') {
    $badge.classList.add('state-complete');
  } else if (state === '待机' || state.includes('INIT')) {
    $badge.classList.add('state-idle');
  } else {
    $badge.classList.add('state-active');
  }

  if (prevState && $info) {
    const prevDisplay = prevState.replace(/^S\d+:\s*/, '').trim() || prevState;
    $info.textContent = `↑ ${prevDisplay}`;
    setTimeout(() => { if ($info) $info.textContent = ''; }, 4000);
  }
}

function updateAiInfo(data) {
  const $info = document.getElementById('sopAiInfo');
  if (!$info || !data) return;
  if (data.event_type === 'safety') {
    const items = (data.detections || []).map(d => `${d.class_name}(${(d.conf*100).toFixed(0)}%)`).join(' ');
    if (items) $info.textContent = `🛡️ ${items}`;
  } else if (data.event_type === 'sop_detection') {
    const items = (data.detections || []).map(d => d.class_name).join(', ');
    if (items) $info.textContent = `📍 ${items}`;
  } else if (data.score !== undefined) {
    $info.textContent = `⭐ 评分: ${data.score}分${data.reason ? ' — ' + data.reason : ''}`;
  }
}

function updateWsStatus(state, text) {
  const $status = document.getElementById('wsStatus');
  const $dot    = document.getElementById('wsStatusDot');
  const $txt    = document.getElementById('wsStatusText');
  if (!$status || !$dot || !$txt) return;
  $status.className = 'ws-status';
  $dot.className = 'ws-status-dot';
  if (state === 'connected') { $status.classList.add('ws-connected'); $dot.classList.add('ws-connected'); }
  else if (state === 'error') { $status.classList.add('ws-error'); $dot.classList.add('ws-error'); }
  $txt.textContent = text;
}

function syncProcessFromState(state) {
  // 后端 SOPState 枚举值（.value）映射到前端工序步骤索引
  // 后端广播的是中文枚举值，如 "S0: 劳保检查"、"S1: 拆卸杠杆" 等
  const stateToStep = {
    'S0: 劳保检查': 0,    // S0 → 工序 0 (劳保检查)
    'S1: 拆卸杠杆': 1,    // S1 → 工序 1 (拆解杠杆)
    'S2: 清洁球头': 2,    // S2 → 工序 2 (拆解球头、清理胶水)
    'S3: 检查整杆': 3,    // S3 → 工序 3 (检查高度调整阀棒)
    'S4: 装配球头': 4,    // S4 → 工序 4 (涂装配膏、组装球头密封套)
    'S5: 装配套筒': 5,    // S5 → 工序 5 (组装套筒)
    'S6: 组装杠杆': 6,    // S6 → 工序 6 (组装杠杆)
    'S7: 完成': 7,        // S7 → 全部完成
  };
  const targetStep = stateToStep[state];
  if (targetStep === undefined) {
    console.warn('[Sync] 未知状态:', state);
    return;
  }
  if (targetStep === currentStep) return;

  // 前进：逐步推进到目标步骤
  if (targetStep > currentStep) {
    while (currentStep < targetStep && currentStep < PROCESSES.length) {
      stepTimes[currentStep] = timerSeconds;
      currentStep++;
    }
    renderProcessList();
    renderProgressSteps();
    updateProgress();
    startStepTimer();
    console.log(`[Sync] 工序同步到步骤 ${currentStep} (状态: ${state})`);
  }
  // 后退：重置到目标步骤（循环播放时可能后退）
  else if (targetStep >= 0) {
    currentStep = targetStep;
    renderProcessList();
    renderProgressSteps();
    updateProgress();
    startStepTimer();
    console.log(`[Sync] 工序回退到步骤 ${currentStep} (状态: ${state})`);
  }
}

// ============================================================
//  工序列表渲染
// ============================================================
function formatTime(sec) {
  const m = String(Math.floor(sec / 60)).padStart(2, "0");
  const s = String(sec % 60).padStart(2, "0");
  return `${m}:${s}`;
}

function renderProcessList() {
  const procs = PROCESSES;
  $processList.innerHTML = procs.map((proc, i) => {
    let status = "pending", statusText = "待执行";
    let timeDisplay = `预计 ${proc.estimatedTime} 分钟`;
    if (i < currentStep) {
      status = "completed"; statusText = "已完成";
      timeDisplay = `用时 ${formatTime(stepTimes[i] || 0)}`;
    } else if (i === currentStep) {
      status = "active"; statusText = "进行中";
      timeDisplay = `已用时 ${formatTime(timerSeconds)}`;
    }
    return `
      <div class="process-item ${status}" data-index="${i}">
        <div class="process-item-icon">
          ${status === "completed"
            ? '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg>'
            : proc.id}
        </div>
        <div class="process-item-content">
          <div class="process-item-name">${proc.name}</div>
          <div class="process-item-time">
            ${status === "completed" ? "✓ 已完成" : status === "active" ? "⏱ 进行中..." : `预计 ${proc.estimatedTime} 分钟`}
          </div>
        </div>
        <div class="process-item-right">
          <span class="process-item-duration ${status}">${timeDisplay}</span>
          <span class="process-item-status">${statusText}</span>
        </div>
      </div>`;
  }).join("");
  $processCount.textContent = `${currentStep}/${procs.length}`;
}

function renderProgressSteps() {
  $progressSteps.innerHTML = PROCESSES.map((proc, i) => {
    let cls = "pending";
    if (i < currentStep) cls = "completed";
    else if (i === currentStep) cls = "active";
    return `<div class="progress-step ${cls}">${proc.name}</div>`;
  }).join("");
}

function updateProgress() {
  const pct = Math.round((currentStep / PROCESSES.length) * 100);
  $progressBarFill.style.width = pct + "%";
  $progressPercentage.textContent = pct + "%";
}

function startStepTimer() {
  clearInterval(timerInterval);
  timerSeconds = 0;
  timerInterval = setInterval(() => {
    timerSeconds++;
    const el = document.querySelector('.process-item.active .process-item-duration');
    if (el) el.textContent = `已用时 ${formatTime(timerSeconds)}`;
  }, 1000);
}

function updateClock() {
  const now = new Date();
  $currentTime.textContent = now.toLocaleString(SYS_CFG.language, {
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  });
}

// ============================================================
//  事件绑定
// ============================================================
function bindEvents() {
  // 启动引擎
  $btnEngineStart.addEventListener("click", startEngine);

  // 停止引擎
  $btnEngineStop.addEventListener("click", stopEngine);

  // 全屏
  const $btnFullscreen = document.getElementById("btnFullscreen");
  const $videoContainer = document.getElementById("videoContainer");
  if ($btnFullscreen) {
    $btnFullscreen.addEventListener("click", () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else $videoContainer.requestFullscreen?.();
    });
  }

  // 截图
  const $btnScreenshot = document.getElementById("btnScreenshot");
  if ($btnScreenshot) {
    $btnScreenshot.addEventListener("click", takeScreenshot);
  }
}
