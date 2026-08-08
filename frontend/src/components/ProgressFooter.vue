<script setup>
/**
 * 底部总进度条
 * 显示整体完成百分比与各工序节点状态
 */
import { useSopStore } from '@/stores/sop'

const sop = useSopStore()

function stepClass(i) {
  if (i < sop.currentStep || sop.taskCompleted) return 'completed'
  if (i === sop.currentStep) return 'active'
  return 'pending'
}
</script>

<template>
  <footer class="progress-footer">
    <div class="progress-info">
      <span class="progress-label">总进度</span>
      <span class="progress-percentage">{{ sop.progressPercent }}%</span>
    </div>
    <div class="progress-bar-track">
      <div class="progress-bar-fill" :style="{ width: sop.progressPercent + '%' }"></div>
    </div>
    <div class="progress-steps">
      <div v-for="(proc, i) in sop.processes" :key="proc.id"
           :class="['progress-step', stepClass(i)]">
        {{ proc.name }}
      </div>
    </div>
  </footer>
</template>
