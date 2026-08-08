<script setup>
/**
 * SOP 状态机实时状态面板（叠加在视频画面左下角）
 * 显示当前 SOP 状态徽章 + AI 实时提示信息
 */
import { ref, watch, onUnmounted } from 'vue'
import { useSopStore } from '@/stores/sop'

const sop = useSopStore()

// 上一状态提示（显示 4 秒后隐藏，让位给 AI 信息）
const prevInfo = ref('')
let prevTimer = null

watch(
  () => sop.sopPrevState,
  (prev) => {
    if (!prev) return
    const display = prev.replace(/^S\d+:\s*/, '').trim() || prev
    prevInfo.value = `↑ ${display}`
    clearTimeout(prevTimer)
    prevTimer = setTimeout(() => (prevInfo.value = ''), 4000)
  }
)

onUnmounted(() => clearTimeout(prevTimer))
</script>

<template>
  <div class="sop-state-panel">
    <div :class="['sop-state-badge', sop.sopStateClass]">
      <span class="sop-state-icon">●</span>
      <span>{{ sop.sopStateDisplay }}</span>
    </div>
    <div class="sop-ai-info">{{ prevInfo || sop.aiInfo }}</div>
  </div>
</template>
