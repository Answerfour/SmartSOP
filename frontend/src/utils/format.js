/**
 * 通用格式化工具
 */

/** 秒数格式化为 mm:ss */
export function formatTime(sec) {
  const m = String(Math.floor(sec / 60)).padStart(2, '0')
  const s = String(sec % 60).padStart(2, '0')
  return `${m}:${s}`
}
