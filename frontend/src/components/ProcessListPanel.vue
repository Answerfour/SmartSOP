<script setup>
/**
 * 工序流程列表面板
 * 根据 SOP 状态机同步结果展示各工序的待执行/进行中/已完成状态
 */
import { computed } from 'vue'
import { useSopStore } from '@/stores/sop'
import { formatTime } from '@/utils/format'

const sop = useSopStore()

/** 计算每个工序的状态与时间显示 */
const items = computed(() =>
  sop.processes.map((proc, i) => {
    let status = 'pending'
    let statusText = '待执行'
    let timeDisplay = `预计 ${proc.estimatedTime} 分钟`
    if (i < sop.currentStep) {
      status = 'completed'
      statusText = '已完成'
      timeDisplay = `用时 ${formatTime(sop.stepTimes[i] || 0)}`
    } else if (i === sop.currentStep && !sop.taskCompleted) {
      status = 'active'
      statusText = '进行中'
      timeDisplay = `已用时 ${formatTime(sop.timerSeconds)}`
    } else if (sop.taskCompleted) {
      status = 'completed'
      statusText = '已完成'
      timeDisplay = `用时 ${formatTime(sop.stepTimes[i] || 0)}`
    }
    return { ...proc, status, statusText, timeDisplay }
  })
)
</script>

<template>
  <div class="process-card">
    <div class="card-header">
      <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor"
           stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <line x1="8" y1="6" x2="21" y2="6"/>
        <line x1="8" y1="12" x2="21" y2="12"/>
        <line x1="8" y1="18" x2="21" y2="18"/>
        <line x1="3" y1="6" x2="3.01" y2="6"/>
        <line x1="3" y1="12" x2="3.01" y2="12"/>
        <line x1="3" y1="18" x2="3.01" y2="18"/>
      </svg>
      工序流程
      <span class="process-count">{{ sop.completedCount }}/{{ sop.totalProcesses }}</span>
    </div>

    <div class="process-list">
      <div v-for="item in items" :key="item.id"
           :class="['process-item', item.status]">
        <div class="process-item-icon">
          <svg v-if="item.status === 'completed'" viewBox="0 0 24 24" width="16" height="16"
               fill="none" stroke="currentColor" stroke-width="3">
            <polyline points="20 6 9 17 4 12"/>
          </svg>
          <template v-else>{{ item.id }}</template>
        </div>
        <div class="process-item-content">
          <div class="process-item-name">{{ item.name }}</div>
          <div class="process-item-time">
            {{ item.status === 'completed' ? '✓ 已完成'
               : item.status === 'active' ? '⏱ 进行中...'
               : `预计 ${item.estimatedTime} 分钟` }}
          </div>
        </div>
        <div class="process-item-right">
          <span :class="['process-item-duration', item.status]">{{ item.timeDisplay }}</span>
          <span class="process-item-status">{{ item.statusText }}</span>
        </div>
      </div>
    </div>
  </div>
</template>
