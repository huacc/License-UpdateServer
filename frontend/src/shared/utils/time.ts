/** 将 ISO 时间格式化为紧凑日期时间，缺失时返回占位符。 */
export function formatDateTime(value?: string | null): string {
  if (!value) {
    return '-'
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

/** 计算相对时间文案，使用服务端可信时间作为基准，避免客户端时间漂移影响展示。 */
export function formatRelativeTime(value?: string | null, nowIso = '2026-06-11T02:30:00Z'): string {
  if (!value) {
    return '从未'
  }
  const current = new Date(nowIso).getTime()
  const target = new Date(value).getTime()
  if (Number.isNaN(target)) {
    return value
  }
  const diffMinutes = Math.max(0, Math.floor((current - target) / 60_000))
  if (diffMinutes < 60) {
    return `${diffMinutes} 分钟前`
  }
  const diffHours = Math.floor(diffMinutes / 60)
  if (diffHours < 24) {
    return `${diffHours} 小时前`
  }
  return `${Math.floor(diffHours / 24)} 天前`
}

/** 判断心跳是否超过 24 小时，用于客户实例列表中的心跳异常提示。 */
export function isHeartbeatStale(value?: string | null, nowIso = '2026-06-11T02:30:00Z'): boolean {
  if (!value) {
    return true
  }
  const diffMs = new Date(nowIso).getTime() - new Date(value).getTime()
  return diffMs > 24 * 60 * 60 * 1000
}

/** 截断机器指纹摘要，避免页面展示或复制完整指纹。 */
export function formatFingerprintDigest(value?: string | null, prefixLength = 8): string {
  if (!value) {
    return '-'
  }
  return `${value.slice(0, prefixLength)}...`
}
