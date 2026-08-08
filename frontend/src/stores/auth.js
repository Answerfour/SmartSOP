/**
 * 认证状态管理（Pinia）
 * 登录验证、锁定策略、会话超时
 */
import { defineStore } from 'pinia'
import { CONFIG } from '@/config'

const SESSION_KEY = 'smartsop_session'

function loadSession() {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY)
    if (!raw) return null
    const data = JSON.parse(raw)
    // 会话超时检查
    const timeout = CONFIG.login.sessionTimeout
    if (timeout > 0 && Date.now() - data.loginAt > timeout * 1000) {
      sessionStorage.removeItem(SESSION_KEY)
      return null
    }
    return data
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: loadSession(),           // { username, displayName, role, loginAt }
    failedAttempts: 0,
    lockedUntil: 0,                // 锁定截止时间戳
    loginError: '',
  }),

  getters: {
    isLoggedIn: (state) => !!state.user,
    isLocked: (state) => Date.now() < state.lockedUntil,
    lockRemainSeconds: (state) =>
      Math.max(0, Math.ceil((state.lockedUntil - Date.now()) / 1000)),
  },

  actions: {
    /**
     * 登录验证（本地账号表）
     * @returns {boolean} 是否成功
     */
    login(username, password) {
      this.loginError = ''

      if (this.isLocked) {
        this.loginError = `账号已锁定，请 ${this.lockRemainSeconds} 秒后重试`
        return false
      }

      const account = CONFIG.accounts.find((a) => a.username === username)
      if (!account || account.password !== password) {
        this.failedAttempts++
        const remain = CONFIG.login.maxAttempts - this.failedAttempts
        if (remain <= 0) {
          this.lockedUntil = Date.now() + CONFIG.login.lockoutSeconds * 1000
          this.failedAttempts = 0
          this.loginError = `连续错误次数过多，账号锁定 ${CONFIG.login.lockoutSeconds} 秒`
        } else {
          this.loginError = `用户名或密码错误，还可尝试 ${remain} 次`
        }
        return false
      }

      // 登录成功
      this.failedAttempts = 0
      this.user = {
        username: account.username,
        displayName: account.displayName,
        role: account.role,
        loginAt: Date.now(),
      }
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(this.user))
      return true
    },

    /** 退出登录 */
    logout() {
      this.user = null
      sessionStorage.removeItem(SESSION_KEY)
    },
  },
})
