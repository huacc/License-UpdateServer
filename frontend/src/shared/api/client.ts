import axios, { AxiosHeaders, type AxiosError, type AxiosRequestConfig } from 'axios'

import { ADMIN_API_BASE } from '@/shared/constants'
import { useAuthStore } from '@/shared/stores/authStore'
import type { AdminErrorResponse, AdminResponse } from '@/shared/types/api'
import { logError, logInfo } from '@/shared/utils/logger'

import { getApiErrorMessage } from './errorMap'

/** 管理面成功响应包络，对齐 P9 admin_v1 响应。 */
type AdminSuccessEnvelope<TData> = AdminResponse<TData> & { success: true }

/** 兼容 UI 设计文档 9 早期 code/message 错误包络和 P9 errorCode/errorMessage 错误包络。 */
interface ApiErrorPayload extends Partial<AdminErrorResponse> {
  code?: string
}

/** 管理面 API 客户端错误，集中承载错误码、HTTP 状态和 requestId。 */
export class ApiClientError extends Error {
  /** 后端错误码或 HTTP 兜底错误码。 */
  readonly code: string

  /** HTTP 状态码，网络错误时为空。 */
  readonly status?: number

  /** 后端 requestId，用于审计追溯和问题定位。 */
  readonly requestId?: string

  /** 创建一个标准 API 错误对象。 */
  constructor(message: string, code: string, status?: number, requestId?: string) {
    super(message)
    this.name = 'ApiClientError'
    this.code = code
    this.status = status
    this.requestId = requestId
  }
}

/** 生成前端请求追踪 ID，便于 MSW、后端日志和测试证据串联。 */
function createRequestId(): string {
  if (globalThis.crypto?.randomUUID) {
    return `fe_${globalThis.crypto.randomUUID()}`
  }
  return `fe_${Date.now()}_${Math.random().toString(16).slice(2)}`
}

/** 处理管理员认证失效，清理本地会话并跳转登录页。 */
function handleUnauthorized(requestId?: string) {
  logInfo('api_unauthorized_redirect', { intent: '管理员会话失效后清理会话并跳转登录页', requestId })
  useAuthStore.getState().logout()
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('mc-ops:auth-expired', { detail: { requestId } }))
    if (window.location.pathname !== '/login') {
      window.history.pushState({}, '', '/login')
    }
  }
}

/** 从错误响应包络中读取后端 requestId。 */
function readRequestId(error: AxiosError<ApiErrorPayload>): string | undefined {
  const headerValue = error.response?.headers?.['x-request-id']
  if (typeof headerValue === 'string') {
    return headerValue
  }
  return error.response?.data?.requestId
}

/** 将任意 axios 错误规范化为 ApiClientError。 */
function normalizeApiError(error: unknown): ApiClientError {
  if (error instanceof ApiClientError) {
    if (error.status === 401) {
      handleUnauthorized(error.requestId)
    }
    return error
  }

  if (axios.isAxiosError<ApiErrorPayload>(error)) {
    const status = error.response?.status
    const payload = error.response?.data
    const code = payload?.errorCode ?? payload?.code ?? (status ? `HTTP-${status}` : 'NETWORK-0001')
    const requestId = readRequestId(error)
    const message = getApiErrorMessage(code, payload?.errorMessage ?? payload?.message ?? error.message)
    if (status === 401) {
      handleUnauthorized(requestId)
    }
    logError('api_request_failed', { intent: '记录管理面 API 调用失败', code, status, requestId })
    return new ApiClientError(message, code, status, requestId)
  }

  logError('api_request_failed_unknown', { intent: '记录未知 API 调用异常', message: String(error) })
  return new ApiClientError(getApiErrorMessage(undefined, String(error)), 'UNKNOWN-0001')
}

/** 管理面 axios 实例，只负责统一 baseURL、超时和请求头注入。 */
export const adminHttp = axios.create({
  baseURL: ADMIN_API_BASE,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
})

adminHttp.interceptors.request.use((config) => {
  const requestId = createRequestId()
  const headers = AxiosHeaders.from(config.headers)
  const token = useAuthStore.getState().sessionToken
  headers.set('X-Request-ID', requestId)
  if (typeof FormData !== 'undefined' && config.data instanceof FormData) {
    headers.delete('Content-Type')
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  config.headers = headers
  logInfo('api_request_start', {
    intent: '调用管理面 API 并注入 request_id 与管理员会话',
    method: config.method ?? 'get',
    url: config.url ?? '',
    requestId,
  })
  return config
})

/** 发送管理面请求并解包 P9 admin_v1 响应 data 字段。 */
export async function adminRequest<TData>(config: AxiosRequestConfig): Promise<TData> {
  try {
    const response = await adminHttp.request<AdminSuccessEnvelope<TData> | AdminErrorResponse>(config)
    const payload = response.data
    if (!payload.success) {
      const message = getApiErrorMessage(payload.errorCode, payload.errorMessage ?? payload.message)
      throw new ApiClientError(message, payload.errorCode, response.status, payload.requestId)
    }
    logInfo('api_request_success', {
      intent: '管理面 API 调用成功并完成响应 data 解包',
      method: config.method ?? 'get',
      url: config.url ?? '',
      requestId: payload.requestId,
    })
    return payload.data
  } catch (error) {
    throw normalizeApiError(error)
  }
}
