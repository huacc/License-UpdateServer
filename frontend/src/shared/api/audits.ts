import type { AdminPage } from '@/shared/types/api'
import type { AuditAction, AuditEntry, AuditObjectType } from '@/shared/types/audit'
import { logInfo } from '@/shared/utils/logger'

import { adminRequest } from './client'
import { normalizeAudit, normalizePage, toBackendPageParams } from './normalizers'

/** 审计查询参数。 */
export interface AuditQuery {
  page?: number
  pageSize?: number
  keyword?: string
  action?: AuditAction
  customerId?: string
  instanceId?: string
  requestId?: string
  auditId?: string
  objectType?: AuditObjectType
  objectId?: string
  result?: AuditEntry['result']
  timeFrom?: string
  timeTo?: string
}

/** 审计 API。 */
export const auditsApi = {
  /** 查询审计分页列表。 */
  async list(params?: AuditQuery): Promise<AdminPage<AuditEntry>> {
    logInfo('audits_api_list', { intent: '查询审计分页列表' })
    const backendParams = toBackendPageParams(params)
    if (params?.customerId) {
      backendParams.customer_id = params.customerId
      delete backendParams.customerId
    }
    if (params?.instanceId) {
      backendParams.instance_id = params.instanceId
      delete backendParams.instanceId
    }
    if (params?.objectType && params.objectId) {
      backendParams[`${params.objectType}_id`] = params.objectId
      delete backendParams.objectType
      delete backendParams.objectId
    }
    if (params?.requestId) {
      backendParams.request_id = params.requestId
      delete backendParams.requestId
    }
    if (params?.auditId) {
      backendParams.audit_id = params.auditId
      delete backendParams.auditId
    }
    if (params?.timeFrom) {
      backendParams.occurred_from = params.timeFrom
      delete backendParams.timeFrom
    }
    if (params?.timeTo) {
      backendParams.occurred_to = params.timeTo
      delete backendParams.timeTo
    }
    const page = await adminRequest<AdminPage<AuditEntry>>({ url: '/audits', method: 'GET', params: backendParams })
    return normalizePage(page, normalizeAudit)
  },

  /** 查询审计详情。 */
  async get(auditId: string): Promise<AuditEntry> {
    logInfo('audits_api_get', { intent: '查询审计详情', auditId })
    return normalizeAudit(await adminRequest<AuditEntry>({ url: `/audits/${auditId}`, method: 'GET' }))
  },
}
