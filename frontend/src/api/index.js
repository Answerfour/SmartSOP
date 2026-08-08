/**
 * API 请求封装
 * 统一处理超时、Token、错误格式，对接后端 /api/v1 接口
 */
import { CONFIG } from '@/config'

const SERVER_CFG = CONFIG.server

export const apiEnabled = !!(SERVER_CFG && SERVER_CFG.baseUrl)

/**
 * 通用请求方法
 * @param {string} endpoint 端点路径（以 / 开头）
 * @param {RequestInit} options fetch 选项
 */
export async function request(endpoint, options = {}) {
  if (!apiEnabled) throw new Error('API 未配置')
  const url = SERVER_CFG.baseUrl.replace(/\/$/, '') + endpoint
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), SERVER_CFG.timeout || 10000)
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) }
  if (SERVER_CFG.token) headers['Authorization'] = `Bearer ${SERVER_CFG.token}`
  try {
    const resp = await fetch(url, { ...options, headers, signal: controller.signal })
    clearTimeout(timeoutId)
    if (!resp.ok) {
      const errBody = await resp.json().catch(() => ({}))
      throw new Error(errBody.message || errBody.detail || `HTTP ${resp.status}`)
    }
    return await resp.json()
  } catch (err) {
    clearTimeout(timeoutId)
    if (err.name === 'AbortError') throw new Error('请求超时')
    throw err
  }
}

/** 获取会话信息 */
export function getSession() {
  return request('/session')
}

/** 启动引擎 */
export function engineStart(opts = {}) {
  return request('/engine/start', {
    method: 'POST',
    body: JSON.stringify({ loop: true, ...opts }),
  })
}

/** 停止引擎 */
export function engineStop() {
  return request('/engine/stop', { method: 'POST' })
}

/** 获取引擎状态 */
export function engineStatus() {
  return request('/engine/status')
}
