<script setup>
/**
 * 引擎控制面板
 * 启动/停止 AI 引擎、循环播放与实时模式选项、会话与视频信息、错误提示
 */
import { useEngineStore } from '@/stores/engine'

const engine = useEngineStore()
</script>

<template>
  <div class="process-card engine-control-card">
    <div class="card-header">
      <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor"
           stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>
      </svg>
      AI 引擎控制
      <span :class="['engine-status-badge', engine.engineState]">{{ engine.stateText }}</span>
    </div>

    <div class="engine-control-body">
      <div class="engine-info">
        <div class="engine-info-row">
          <span class="engine-label">状态</span>
          <span class="engine-value">{{ engine.stateText }}</span>
        </div>
        <div class="engine-info-row">
          <span class="engine-label">会话</span>
          <span class="engine-value engine-session-id">{{ engine.engineSessionId || engine.sessionId }}</span>
        </div>
        <div class="engine-info-row">
          <span class="engine-label">视频</span>
          <span class="engine-value">{{ engine.videoName || '—' }}</span>
        </div>
        <div v-if="engine.engineError" class="engine-info-row">
          <span class="engine-label">错误</span>
          <span class="engine-value engine-error">{{ engine.engineError }}</span>
        </div>
      </div>

      <div class="engine-buttons">
        <button class="btn-engine btn-engine-start" :disabled="!engine.canStart"
                @click="engine.startEngine()">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
            <polygon points="5 3 19 12 5 21 5 3"/>
          </svg>
          启动引擎
        </button>
        <button class="btn-engine btn-engine-stop" :disabled="!engine.canStop"
                @click="engine.stopEngine()">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
            <rect x="6" y="6" width="12" height="12" rx="1"/>
          </svg>
          停止
        </button>
      </div>

      <div class="engine-options">
        <label class="engine-option">
          <input v-model="engine.loop" type="checkbox" :disabled="engine.running" />
          循环播放视频
        </label>
        <label class="engine-option">
          <input v-model="engine.realtime" type="checkbox" :disabled="engine.running" />
          实时推理模式
        </label>
      </div>
    </div>
  </div>
</template>
