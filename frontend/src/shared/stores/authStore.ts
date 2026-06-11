import { create } from 'zustand'

import { logInfo } from '@/shared/utils/logger'

const AUTH_STORAGE_KEY = 'mc_ops_admin_session'

/** 当前管理员会话状态。 */
export interface AdminSessionState {
  isAuthenticated: boolean
  adminName: string
  sessionToken: string | null
  login: (adminName: string, sessionToken: string) => void
  logout: () => void
}

/** 从浏览器本地存储读取管理员会话。 */
function readStoredSession(): Pick<AdminSessionState, 'adminName' | 'isAuthenticated' | 'sessionToken'> {
  if (typeof window === 'undefined') {
    return { adminName: '', isAuthenticated: false, sessionToken: null }
  }
  const raw = window.localStorage.getItem(AUTH_STORAGE_KEY)
  if (!raw) {
    return { adminName: '', isAuthenticated: false, sessionToken: null }
  }
  try {
    const parsed = JSON.parse(raw) as { adminName?: string; sessionToken?: string }
    return {
      adminName: parsed.adminName ?? '',
      isAuthenticated: Boolean(parsed.sessionToken),
      sessionToken: parsed.sessionToken ?? null,
    }
  } catch {
    window.localStorage.removeItem(AUTH_STORAGE_KEY)
    return { adminName: '', isAuthenticated: false, sessionToken: null }
  }
}

const initialSession = readStoredSession()

/** 单管理员会话 Store，对齐 UI 设计文档 3 的单管理员控制台模型。 */
export const useAuthStore = create<AdminSessionState>((set) => ({
  ...initialSession,
  login: (adminName, sessionToken) => {
    logInfo('admin_login_store_update', { intent: '保存管理员会话用于路由守卫', adminName })
    window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify({ adminName, sessionToken }))
    set({ adminName, isAuthenticated: true, sessionToken })
  },
  logout: () => {
    logInfo('admin_logout_store_update', { intent: '清除管理员会话并触发登录跳转' })
    window.localStorage.removeItem(AUTH_STORAGE_KEY)
    set({ adminName: '', isAuthenticated: false, sessionToken: null })
  },
}))
