import { useAuthStore } from '@/shared/stores/authStore'
import { logInfo } from '@/shared/utils/logger'

import { adminRequest } from './client'

/** 管理员登录请求体。 */
export interface LoginRequest {
  username: string
  password: string
}

/** 管理员登录会话数据。 */
export interface LoginSession {
  username: string
  sessionToken: string
  expiresAt: string
  expiresIn?: number
}

/** 修改管理员密码请求体。 */
export interface ChangePasswordRequest {
  oldPassword: string
  newPassword: string
}

/** 当前管理员信息。 */
export interface CurrentAdmin {
  username: string
  expiresAt?: string
  expiresIn?: number
}

/** 管理面会话 API。 */
export const authApi = {
  /** 登录并把后端会话写入统一登录 Store。 */
  async login(payload: LoginRequest): Promise<LoginSession> {
    logInfo('auth_api_login', { intent: '调用管理面登录接口并保存会话', username: payload.username })
    const session = await adminRequest<LoginSession>({ url: '/auth/login', method: 'POST', data: payload })
    useAuthStore.getState().login(session.username, session.sessionToken)
    return session
  },

  /** 查询当前管理员会话。 */
  me(): Promise<CurrentAdmin> {
    logInfo('auth_api_me', { intent: '查询当前管理员会话' })
    return adminRequest<CurrentAdmin>({ url: '/auth/me', method: 'GET' })
  },

  /** 登出并清理统一登录 Store。 */
  async logout(): Promise<void> {
    logInfo('auth_api_logout', { intent: '调用管理面登出接口并清理会话' })
    try {
      await adminRequest<{ loggedOut: boolean }>({ url: '/auth/logout', method: 'POST' })
    } finally {
      useAuthStore.getState().logout()
    }
  },

  /** 修改单管理员密码。 */
  async changePassword(payload: ChangePasswordRequest): Promise<{ changed: boolean }> {
    logInfo('auth_api_change_password', { intent: '调用管理面修改密码接口' })
    await adminRequest<{ username: string }>({ url: '/auth/change-password', method: 'POST', data: payload })
    return { changed: true }
  },
}
