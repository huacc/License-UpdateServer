import './professional.css'

import type { LicenseState } from '@/shared/types/enums'

/** License 状态徽章尺寸。 */
export type LicenseStatusBadgeSize = 'sm' | 'md'

/** License 状态徽章入参，对齐 UI 设计文档 5.1 与 6.1。 */
export interface LicenseStatusBadgeProps {
  state: LicenseState
  daysRemaining?: number
  leaseExpiresAt?: string
  size?: LicenseStatusBadgeSize
  showDot?: boolean
}

/** License 状态展示配置。 */
interface LicenseStatusViewConfig {
  label: string
  tone: 'success' | 'warning' | 'danger' | 'neutral' | 'primary'
}

const licenseStatusConfig: Record<LicenseState, LicenseStatusViewConfig> = {
  issued: { label: '已签发', tone: 'primary' },
  valid: { label: '有效', tone: 'success' },
  expiring_soon: { label: '即将到期', tone: 'warning' },
  expired: { label: '已过期', tone: 'danger' },
  revoked: { label: '已吊销', tone: 'danger' },
  inactive: { label: '未激活', tone: 'neutral' },
  leased: { label: '租约中', tone: 'primary' },
}

/** 生成 License 状态徽章的辅助说明，避免页面重复拼接文案。 */
function buildLicenseStatusHint(state: LicenseState, daysRemaining?: number, leaseExpiresAt?: string): string {
  if (state === 'expiring_soon' && typeof daysRemaining === 'number') {
    return `剩余 ${daysRemaining} 天`
  }
  if (state === 'leased' && leaseExpiresAt) {
    return `租约至 ${leaseExpiresAt}`
  }
  return licenseStatusConfig[state].label
}

/** 渲染 License 状态徽章，覆盖 UI 设计文档 6.1 的全部 LicenseState。 */
export function LicenseStatusBadge({
  state,
  daysRemaining,
  leaseExpiresAt,
  size = 'md',
  showDot = true,
}: LicenseStatusBadgeProps) {
  const config = licenseStatusConfig[state]
  const hint = buildLicenseStatusHint(state, daysRemaining, leaseExpiresAt)

  return (
    <span
      aria-label={`License 状态：${config.label}`}
      className={`professional-badge professional-badge--${config.tone} professional-badge--${size}`}
      data-state={state}
    >
      {showDot && <span className="professional-badge__dot" />}
      <span>{config.label}</span>
      {hint !== config.label && <span className="professional-badge__hint">{hint}</span>}
    </span>
  )
}
