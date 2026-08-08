<script setup>
/**
 * 评分弹层
 * 任务完成后展示考核评分表、AI 实时评分与评分等级
 */
import { computed } from 'vue'
import { CONFIG } from '@/config'
import { useSopStore } from '@/stores/sop'

const emit = defineEmits(['close'])

const sop = useSopStore()
const scoring = CONFIG.scoring

/** 根据最新 AI 评分计算等级 */
const level = computed(() => {
  if (!sop.latestScore) return null
  return scoring.levels.find((l) => sop.latestScore.score >= l.min) || null
})

/** 最近 5 条评分事件（倒序） */
const recentEvents = computed(() => sop.scoreEvents.slice(-5).reverse())
</script>

<template>
  <div class="score-modal-mask" @click.self="emit('close')">
    <div class="score-modal">
      <div class="score-modal-header">
        <h2>{{ scoring.title }}</h2>
        <button class="score-modal-close" title="关闭" @click="emit('close')">✕</button>
      </div>

      <!-- AI 实时评分 -->
      <div class="score-result">
        <div v-if="sop.latestScore" class="score-result-value"
             :style="{ color: level?.color }">
          <span class="score-number">{{ sop.latestScore.score }}</span>
          <span class="score-unit">/ {{ scoring.totalScore }} 分</span>
          <span v-if="level" class="score-level" :style="{ background: level.color }">
            {{ level.label }}
          </span>
        </div>
        <div v-else class="score-result-empty">暂无 AI 评分数据</div>
        <div v-if="sop.latestScore?.reason" class="score-reason">
          {{ sop.latestScore.reason }}
        </div>
      </div>

      <!-- 评分表 -->
      <div class="score-table">
        <div v-for="item in scoring.items" :key="item.name" class="score-table-row">
          <div class="score-table-head">
            <span class="score-item-name">{{ item.name }}</span>
            <span class="score-item-max">满分 {{ item.maxScore }} 分</span>
          </div>
          <div class="score-item-desc">{{ item.desc }}</div>
        </div>
        <div class="score-table-foot">
          合格分数线：{{ scoring.passScore }} 分
        </div>
      </div>

      <!-- 评分事件历史 -->
      <div v-if="recentEvents.length" class="score-events">
        <div class="score-events-title">评分记录</div>
        <div v-for="(ev, i) in recentEvents" :key="i" class="score-event-row">
          <span class="score-event-score">⭐ {{ ev.score }} 分</span>
          <span v-if="ev.reason" class="score-event-reason">{{ ev.reason }}</span>
          <span class="score-event-time">
            {{ new Date(ev.at).toLocaleTimeString('zh-CN', { hour12: false }) }}
          </span>
        </div>
      </div>
    </div>
  </div>
</template>
