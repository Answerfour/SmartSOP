/**
 * 实时时钟 Composable
 * 每秒更新一次当前时间显示
 */
import { ref, onMounted, onUnmounted } from 'vue'
import { CONFIG } from '@/config'

export function useClock() {
  const currentTime = ref('')
  let timer = null

  function update() {
    currentTime.value = new Date().toLocaleString(CONFIG.system.language, {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    })
  }

  onMounted(() => {
    update()
    timer = setInterval(update, 1000)
  })

  onUnmounted(() => {
    if (timer) clearInterval(timer)
  })

  return { currentTime }
}
