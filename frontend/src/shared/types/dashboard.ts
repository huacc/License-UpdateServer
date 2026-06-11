import type { AuditEntry } from './audit'

/** 总览指标，对应 UI 设计文档 4.1 的五个核心数字。 */
export interface OpsDashboardMetrics {
  validLicenses: number
  expiringSoon: number
  revoked: number
  activeInstances: number
  pendingReleases: number
}

/** 总览待处理事项，对应到期、续租异常和待发布版本三组清单。 */
export interface OpsDashboardTodos {
  expiring: Array<{
    licenseId: string
    customerName: string
    instanceName: string
    daysRemaining: number
  }>
  leaseAbnormal: Array<{
    instanceId: string
    customerName: string
    instanceName: string
    daysSinceLastLease: number
  }>
  pendingReleases: Array<{
    versionId: string
    version: string
    packageUploaded: boolean
  }>
}

/** 总览页视图模型，用于把多个管理面 API 返回值聚合为 UI 设计文档 4.1 页面数据。 */
export interface OpsDashboardData {
  metrics: OpsDashboardMetrics
  todos: OpsDashboardTodos
  recentAudits: AuditEntry[]
}
