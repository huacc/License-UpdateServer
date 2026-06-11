import type { AdminPage } from '@/shared/types/api'
import type { InstanceDetailData, InstanceRecord } from '@/shared/types/customer'
import { logInfo } from '@/shared/utils/logger'

import { adminRequest } from './client'
import { normalizeInstance, normalizeInstanceDetail, normalizePage, toBackendPageParams } from './normalizers'

/** 实例查询参数。 */
export interface InstanceQuery {
  page?: number
  pageSize?: number
  customerId?: string
  productId?: string
  status?: InstanceRecord['status']
}

/** 创建实例请求体。 */
export interface CreateInstancePayload {
  customerId: string
  productId?: string
  name: string
  environment: InstanceRecord['environment']
  contact?: string
  note?: string
}

/** 更新实例请求体。 */
export type UpdateInstancePayload = Partial<
  Pick<InstanceRecord, 'name' | 'productId' | 'environment' | 'contact' | 'note'>
>

/** 实例管理 API。 */
export const instancesApi = {
  /** 查询实例分页列表。 */
  async list(params?: InstanceQuery): Promise<AdminPage<InstanceRecord>> {
    logInfo('instances_api_list', { intent: '查询实例分页列表' })
    const backendParams = toBackendPageParams(params)
    if (params?.customerId) {
      backendParams.customer_id = params.customerId
      delete backendParams.customerId
    }
    if (params?.productId) {
      backendParams.product_id = params.productId
      delete backendParams.productId
    }
    const page = await adminRequest<AdminPage<InstanceRecord>>({
      url: '/instances',
      method: 'GET',
      params: backendParams,
    })
    return normalizePage(page, normalizeInstance)
  },

  /** 查询实例详情。 */
  async get(instanceId: string): Promise<InstanceDetailData> {
    logInfo('instances_api_get', { intent: '查询实例详情', instanceId })
    return normalizeInstanceDetail(
      await adminRequest<InstanceDetailData>({ url: `/instances/${instanceId}`, method: 'GET' }),
    )
  },

  /** 创建实例。 */
  async create(payload: CreateInstancePayload): Promise<InstanceRecord> {
    logInfo('instances_api_create', { intent: '创建实例', customerId: payload.customerId })
    return normalizeInstance(await adminRequest<InstanceRecord>({ url: '/instances', method: 'POST', data: payload }))
  },

  /** 更新实例基础信息。 */
  async update(instanceId: string, payload: UpdateInstancePayload): Promise<InstanceRecord> {
    logInfo('instances_api_update', { intent: '更新实例基础信息', instanceId })
    return normalizeInstance(
      await adminRequest<InstanceRecord>({ url: `/instances/${instanceId}`, method: 'PATCH', data: payload }),
    )
  },

  /** 停用实例。 */
  async disable(instanceId: string): Promise<InstanceRecord> {
    logInfo('instances_api_disable', { intent: '停用实例并保留审计追溯', instanceId })
    return normalizeInstance(
      await adminRequest<InstanceRecord>({ url: `/instances/${instanceId}/disable`, method: 'POST' }),
    )
  },

  /** 启用实例。 */
  async enable(instanceId: string): Promise<InstanceRecord> {
    logInfo('instances_api_enable', { intent: '启用实例', instanceId })
    return normalizeInstance(
      await adminRequest<InstanceRecord>({ url: `/instances/${instanceId}/enable`, method: 'POST' }),
    )
  },

  /** 吊销实例凭据，后端应将该实例关联的 instance_token 置为 revoked。 */
  async revokeCredential(instanceId: string): Promise<InstanceDetailData> {
    logInfo('instances_api_revoke_credential', { intent: '吊销实例凭据并保留审计', instanceId })
    return normalizeInstanceDetail(
      await adminRequest<InstanceDetailData>({ url: `/instances/${instanceId}/credentials/revoke`, method: 'POST' }),
    )
  },

  /** 重置实例激活配额，后端应写入 token_reset 审计。 */
  async resetActivationQuota(instanceId: string): Promise<InstanceDetailData> {
    logInfo('instances_api_reset_activation_quota', { intent: '重置实例激活配额并保留审计', instanceId })
    return normalizeInstanceDetail(
      await adminRequest<InstanceDetailData>({
        url: `/instances/${instanceId}/activation-quota/reset`,
        method: 'POST',
      }),
    )
  },
}
