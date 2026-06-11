import type { StatusBadgeState } from './StatusBadge'

/** 状态徽章的文案和颜色令牌配置。 */
export interface StatusBadgeConfig {
  label: string
  dotColor: string
  background: string
}

export const statusBadgeConfig: Record<StatusBadgeState, StatusBadgeConfig> = {
  valid: { label: '有效', dotColor: 'var(--license-valid)', background: '#f6ffed' },
  expiring_soon: { label: '即将到期', dotColor: 'var(--license-expiring)', background: '#fffbe6' },
  lease_grace: { label: '宽限期', dotColor: 'var(--license-grace)', background: '#fff7e6' },
  restricted: { label: '受限', dotColor: 'var(--license-restricted)', background: '#fff1f0' },
  expired: { label: '已过期', dotColor: 'var(--license-expired)', background: '#fff1f0' },
  revoked: { label: '已吊销', dotColor: 'var(--license-revoked)', background: '#fff1f0' },
  not_activated: { label: '未激活', dotColor: 'var(--license-unbound)', background: '#fafafa' },
  draft: { label: '草稿', dotColor: 'var(--release-draft)', background: '#fafafa' },
  ready: { label: '待发布', dotColor: 'var(--sign-pending)', background: '#fffbe6' },
  published: { label: '已发布', dotColor: 'var(--release-published)', background: '#f6ffed' },
  archived: { label: '已下架', dotColor: 'var(--release-deprecated)', background: '#fffbe6' },
  verified: { label: '已验签', dotColor: 'var(--sign-verified)', background: '#f6ffed' },
  pending: { label: '待签名', dotColor: 'var(--sign-pending)', background: '#fffbe6' },
  failed: { label: '验签失败', dotColor: 'var(--sign-failed)', background: '#fff1f0' },
}
