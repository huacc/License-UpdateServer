import './status-badge.css'

import { statusBadgeConfig } from './statusBadgeConfig'

export type LicenseBadgeState =
  | 'valid'
  | 'expiring_soon'
  | 'lease_grace'
  | 'restricted'
  | 'expired'
  | 'revoked'
  | 'not_activated'

export type VersionBadgeState = 'draft' | 'ready' | 'published' | 'archived'
export type SignatureBadgeState = 'verified' | 'pending' | 'failed'
export type StatusBadgeState = LicenseBadgeState | VersionBadgeState | SignatureBadgeState

/** StatusBadge 组件入参。 */
export interface StatusBadgeProps {
  state: StatusBadgeState
  text?: string
}

/** 渲染 UI 设计文档 2.4 的统一状态徽章。 */
export function StatusBadge({ state, text }: StatusBadgeProps) {
  const config = statusBadgeConfig[state]

  return (
    <span className="status-badge" style={{ background: config.background }} data-state={state}>
      <span className="status-badge__dot" style={{ background: config.dotColor }} />
      <span>{text ?? config.label}</span>
    </span>
  )
}
