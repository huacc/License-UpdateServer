import './professional.css'

import { Progress } from 'antd'
import { Clock3 } from 'lucide-react'
import { useMemo } from 'react'

import { formatDateTime } from '@/shared/utils/time'

import { calculateLeaseCountdown } from './utils'

/** 租约倒计时入参，对齐 UI 设计文档 5.5。 */
export interface LeaseCountdownProps {
  expiresAt?: string
  leaseExpiresAt?: string
  renewIntervalSec?: number
  trustedServerTime?: string
  lastRenewedAt?: string
  leaseVersion?: number
}

/** 渲染实例租约倒计时，续租展示不改变 License 有效期。 */
export function LeaseCountdown({
  expiresAt,
  leaseExpiresAt,
  renewIntervalSec,
  trustedServerTime,
  lastRenewedAt,
  leaseVersion,
}: LeaseCountdownProps) {
  const actualExpiresAt = expiresAt ?? leaseExpiresAt
  const countdown = useMemo(
    () =>
      actualExpiresAt
        ? calculateLeaseCountdown(actualExpiresAt, renewIntervalSec ?? 86400, trustedServerTime)
        : { expired: true, totalSeconds: 0, days: 0, hours: 0, minutes: 0, percent: 0 },
    [actualExpiresAt, renewIntervalSec, trustedServerTime],
  )

  return (
    <section className="lease-countdown" data-expired={countdown.expired}>
      <div className="lease-countdown__header">
        <Clock3 size={18} />
        <strong>
          {countdown.expired ? '租约已过期' : `${countdown.days} 天 ${countdown.hours} 小时 ${countdown.minutes} 分`}
        </strong>
      </div>
      <Progress
        percent={countdown.percent}
        showInfo={false}
        size="small"
        status={countdown.expired ? 'exception' : 'active'}
      />
      <div className="lease-countdown__meta">
        <span>到期 {formatDateTime(actualExpiresAt)}</span>
        {lastRenewedAt && <span>上次续租 {formatDateTime(lastRenewedAt)}</span>}
        {typeof leaseVersion === 'number' && <span>租约版本 {leaseVersion}</span>}
      </div>
    </section>
  )
}
