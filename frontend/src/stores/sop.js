/**
 * SOP 状态机与工序流程状态管理（Pinia）
 * 处理 WebSocket 推送的状态变更、工序同步、计时与评分
 */
import { defineStore } from 'pinia'
import { CONFIG } from '@/config'

/**
 * 后端 SOPState 枚举值（中文 .value）映射到前端工序步骤索引。
 * 后端广播的是 "S\d+: [中文描述]" 格式字符串，必须按中文字符串精确匹配，
 * 禁止使用枚举常量名（如 S0_SAFETY_CHECK）硬编码。
 */
const STATE_TO_STEP = {
  'S0: 劳保检查': 0,    // S0 → 工序 0 (劳保检查)
  'S1: 拆卸杠杆': 1,    // S1 → 工序 1 (拆解杠杆)
  'S2: 清洁球头': 2,    // S2 → 工序 2 (拆解球头、清理胶水)
  'S3: 检查整杆': 3,    // S3 → 工序 3 (检查高度调整阀棒)
  'S4: 装配球头': 4,    // S4 → 工序 4 (涂装配膏、组装球头密封套)
  'S5: 装配套筒': 5,    // S5 → 工序 5 (组装套筒)
  'S6: 组装杠杆': 6,    // S6 → 工序 6 (组装杠杆)
  'S7: 完成': 7,        // S7 → 全部完成
}

export const useSopStore = defineStore('sop', {
  state: () => ({
    processes: CONFIG.processes,       // 工序定义
    currentStep: 0,                    // 当前工序索引
    stepTimes: {},                     // 各工序完成用时（秒）
    timerSeconds: 0,                   // 当前工序已用时（秒）
    sopState: '待机',                  // 当前 SOP 状态（中文）
    sopPrevState: '',                  // 上一 SOP 状态
    aiInfo: '',                        // AI 实时提示信息
    // 实时评分
    latestScore: null,                 // 最近一次评分 { score, reason }
    scoreEvents: [],                   // 评分事件历史
    taskCompleted: false,              // 任务是否完成
  }),

  getters: {
    totalProcesses: (state) => state.processes.length,
    completedCount: (state) => Math.min(state.currentStep, state.processes.length),
    /** 总进度百分比 */
    progressPercent: (state) =>
      Math.round((Math.min(state.currentStep, state.processes.length) / state.processes.length) * 100),
    /** SOP 状态徽章样式类别 */
    sopStateClass: (state) => {
      if (state.sopState === 'S7: 完成' || state.sopState.includes('完成') || state.sopState === 'PASS') {
        return 'state-complete'
      }
      if (state.sopState === '待机' || state.sopState.includes('INIT')) {
        return 'state-idle'
      }
      return 'state-active'
    },
    /** 去掉 "S\d+: " 前缀后的显示名称 */
    sopStateDisplay: (state) =>
      state.sopState.replace(/^S\d+:\s*/, '').trim() || state.sopState,
  },

  actions: {
    /** 重置工序状态到初始状态（新一轮作业） */
    resetProcessState() {
      this.currentStep = 0
      this.timerSeconds = 0
      this.stepTimes = {}
      this.sopState = '待机'
      this.sopPrevState = ''
      this.aiInfo = ''
      this.latestScore = null
      this.scoreEvents = []
      this.taskCompleted = false
      this._stopTimer()
    },

    /** 启动当前工序计时器 */
    startStepTimer() {
      this._stopTimer()
      this.timerSeconds = 0
      this._timerInterval = setInterval(() => {
        this.timerSeconds++
      }, 1000)
    },

    _stopTimer() {
      if (this._timerInterval) {
        clearInterval(this._timerInterval)
        this._timerInterval = null
      }
    },

    /**
     * 更新 SOP 状态（由 WebSocket state_change 事件调用）
     */
    updateSopState(state, prevState) {
      this.sopPrevState = prevState || ''
      this.sopState = state

      // S0 表示新一轮开始 → 重置工序列表
      if (state === 'S0: 劳保检查') {
        this.resetProcessState()
        this.sopState = state
        return
      }
      this.syncProcessFromState(state)
    },

    /**
     * 根据 SOP 状态同步工序进度
     * 前进：逐步推进；后退：重置到目标步骤（循环播放场景）
     */
    syncProcessFromState(state) {
      const targetStep = STATE_TO_STEP[state]
      if (targetStep === undefined) {
        console.warn('[Sync] 未知状态:', state)
        return
      }
      if (targetStep === this.currentStep) return

      if (targetStep > this.currentStep) {
        // 前进：逐步推进到目标步骤
        while (this.currentStep < targetStep && this.currentStep < this.processes.length) {
          this.stepTimes[this.currentStep] = this.timerSeconds
          this.currentStep++
        }
        this.startStepTimer()
        console.log(`[Sync] 工序同步到步骤 ${this.currentStep} (状态: ${state})`)
      } else if (targetStep >= 0) {
        // 后退：重置到目标步骤
        this.currentStep = targetStep
        this.startStepTimer()
        console.log(`[Sync] 工序回退到步骤 ${this.currentStep} (状态: ${state})`)
      }
    },

    /** 更新 AI 提示信息（由 ai_result / score_update 事件调用） */
    updateAiInfo(data) {
      if (!data) return
      if (data.event_type === 'safety') {
        const items = (data.detections || [])
          .map((d) => `${d.class_name}(${(d.conf * 100).toFixed(0)}%)`)
          .join(' ')
        if (items) this.aiInfo = `🛡️ ${items}`
      } else if (data.event_type === 'sop_detection') {
        const items = (data.detections || []).map((d) => d.class_name).join(', ')
        if (items) this.aiInfo = `📍 ${items}`
      } else if (data.score !== undefined) {
        this.aiInfo = `⭐ 评分: ${data.score}分${data.reason ? ' — ' + data.reason : ''}`
        this.latestScore = { score: data.score, reason: data.reason || '' }
        this.scoreEvents.push({ ...this.latestScore, at: Date.now() })
      }
    },

    /** 任务完成（由 task_complete 事件调用） */
    completeTask() {
      this.currentStep = this.processes.length
      this._stopTimer()
      this.taskCompleted = true
      this.updateSopState('S7: 完成', this.sopState)
      this.taskCompleted = true
      console.log('[WS] 任务完成，所有工序已标记完成')
    },
  },
})
