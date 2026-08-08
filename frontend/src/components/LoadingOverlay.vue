<script setup>
/**
 * 全局加载遮罩
 */
import { useEngineStore } from '@/stores/engine'

const engine = useEngineStore()
</script>

<template>
  <div v-if="engine.isLoading" class="global-loading">
    <div class="loading-spinner"></div>
    <div class="loading-text">{{ engine.loadingText }}</div>
  </div>
</template>
