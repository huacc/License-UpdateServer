/** 租约倒计时计算结果。 */
export interface LeaseCountdownValue {
  expired: boolean
  totalSeconds: number
  days: number
  hours: number
  minutes: number
  percent: number
}

/** 计算租约剩余时间，续租展示不改变 License 有效期。 */
export function calculateLeaseCountdown(
  expiresAt: string,
  renewIntervalSec: number,
  trustedServerTime?: string,
): LeaseCountdownValue {
  const now = trustedServerTime ? new Date(trustedServerTime).getTime() : Date.now()
  const expires = new Date(expiresAt).getTime()
  const totalSeconds = Math.max(0, Math.floor((expires - now) / 1000))
  const days = Math.floor(totalSeconds / 86400)
  const hours = Math.floor((totalSeconds % 86400) / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const percent =
    renewIntervalSec > 0 ? Math.max(0, Math.min(100, Math.round((totalSeconds / renewIntervalSec) * 100))) : 0

  return {
    expired: totalSeconds === 0,
    totalSeconds,
    days,
    hours,
    minutes,
    percent,
  }
}

/** 生成脱敏凭据文案，保留有限前缀和后缀，永远不返回完整明文。 */
export function maskSecretValue(value: string, visibleSuffix = 4): string {
  const suffixLength = Math.min(Math.max(visibleSuffix, 0), Math.max(value.length - 1, 0))
  const suffix = suffixLength > 0 ? value.slice(-suffixLength) : ''
  const prefixMatch = value.match(/^([a-z0-9]+_(?:live|test|inst|dl)_)/i)
  const prefix = prefixMatch?.[1] ?? value.slice(0, Math.min(4, Math.max(value.length - suffixLength - 6, 0)))
  return `${prefix}••••••${suffix}`
}
