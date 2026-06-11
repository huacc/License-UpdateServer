import { logInfo } from '@/shared/utils/logger'

/** UI 设计文档 9.6 要求覆盖的错误码清单。 */
export const uiErrorCodes = ['LIC-0001', 'LIC-0002', 'LIC-0003', 'OPS-0101', 'OPS-0201', 'SYS-0001'] as const

export type UiErrorCode = (typeof uiErrorCodes)[number]

/** 错误码到中文提示的映射，前端只展示可操作信息，不泄露底层异常。 */
export const apiErrorMessages: Record<
  UiErrorCode | 'OPS-0401' | 'OPS-0403' | 'OPS-0404' | 'OPS-0429' | 'OPS-0500',
  string
> = {
  'LIC-0001': 'License 文件格式错误',
  'LIC-0002': '机器码不匹配',
  'LIC-0003': 'License 已过期',
  'OPS-0101': '实例已停用，拒绝签发或续租',
  'OPS-0201': '版本已下架',
  'SYS-0001': '升级包签名或校验失败',
  'OPS-0401': '管理员登录已失效，请重新登录',
  'OPS-0403': '当前管理员无权执行该操作',
  'OPS-0404': '请求的资源不存在',
  'OPS-0429': '连续失败次数过多，请稍后再试',
  'OPS-0500': '服务暂不可用，请稍后重试',
}

/** 将后端错误码转换为 UI 可直接展示的中文提示。 */
export function getApiErrorMessage(code: string | undefined, fallback?: string): string {
  if (code && code in apiErrorMessages) {
    return fallback ?? apiErrorMessages[code as keyof typeof apiErrorMessages]
  }
  logInfo('api_error_code_unmapped', { intent: '记录未映射错误码并使用兜底提示', code: code ?? 'unknown' })
  return fallback ?? '请求失败，请稍后重试'
}
