import type { AuditResult } from './enums'

/** 审计动作枚举，覆盖客户、实例、License、版本、下载授权、API 失败和 token 生命周期关键操作。 */
export type AuditAction =
  | 'auth.login'
  | 'auth.logout'
  | 'customer.create'
  | 'customer.update'
  | 'customer.disable'
  | 'instance.create'
  | 'instance.update'
  | 'instance.disable'
  | 'license.token_rotate'
  | 'license.token_reset'
  | 'license.issue'
  | 'license.offline_issue'
  | 'license.renew'
  | 'license.revoke'
  | 'license.activate'
  | 'license.lease'
  | 'version.create'
  | 'version.publish'
  | 'version.unpublish'
  | 'version.archive'
  | 'update.download_grant'
  | 'update.download'
  | 'api.auth_failed'

/** 审计动作常量数组，用于筛选项和 mock 过滤保持一致。 */
export const auditActions: AuditAction[] = [
  'auth.login',
  'auth.logout',
  'customer.create',
  'customer.update',
  'customer.disable',
  'instance.create',
  'instance.update',
  'instance.disable',
  'license.issue',
  'license.offline_issue',
  'license.renew',
  'license.revoke',
  'license.activate',
  'license.lease',
  'license.token_rotate',
  'license.token_reset',
  'version.create',
  'version.publish',
  'version.unpublish',
  'version.archive',
  'update.download_grant',
  'update.download',
  'api.auth_failed',
]

/** 审计对象类型，用于追溯链从业务对象回跳到审计列表。 */
export type AuditObjectType = 'customer' | 'instance' | 'license' | 'version' | 'request'

/** 审计条目结构，对应 UI §6.5。 */
export interface AuditEntry {
  id: string
  requestId: string
  occurredAt: string
  operator: string
  action: AuditAction
  customerId?: string
  customerName?: string
  instanceId?: string
  instanceName?: string
  licenseId?: string
  versionId?: string
  version?: string
  result: AuditResult
  ip?: string
  paramsDigest?: string
  durationMs?: number
  failureReason?: string
}
