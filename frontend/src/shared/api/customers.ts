import type { AdminPage } from '@/shared/types/api'
import type { CustomerRecord, CustomerStatus, CustomerType } from '@/shared/types/customer'
import { logInfo } from '@/shared/utils/logger'

import { adminRequest } from './client'
import { normalizeCustomer, normalizePage, toBackendPageParams } from './normalizers'

/** 客户查询参数。 */
export interface CustomerQuery {
  page?: number
  pageSize?: number
  keyword?: string
  status?: CustomerStatus
  customerType?: CustomerType
  parentCustomerId?: string
}

/** 创建客户请求体。 */
export type CreateCustomerPayload = Pick<CustomerRecord, 'name'> &
  Partial<Pick<CustomerRecord, 'customerType' | 'parentCustomerId' | 'contact' | 'note'>>

/** 更新客户请求体。 */
export type UpdateCustomerPayload = Partial<
  Pick<CustomerRecord, 'name' | 'customerType' | 'parentCustomerId' | 'contact' | 'note'>
>

/** 客户管理 API。 */
export const customersApi = {
  /** 查询客户分页列表。 */
  async list(params?: CustomerQuery): Promise<AdminPage<CustomerRecord>> {
    logInfo('customers_api_list', { intent: '查询客户分页列表' })
    const backendParams = toBackendPageParams(params)
    if (params?.customerType) {
      backendParams.customer_type = params.customerType
      delete backendParams.customerType
    }
    if (params?.parentCustomerId) {
      backendParams.parent_customer_id = params.parentCustomerId
      delete backendParams.parentCustomerId
    }
    const page = await adminRequest<AdminPage<CustomerRecord>>({
      url: '/customers',
      method: 'GET',
      params: backendParams,
    })
    return normalizePage(page, normalizeCustomer)
  },

  /** 创建客户。 */
  async create(payload: CreateCustomerPayload): Promise<CustomerRecord> {
    logInfo('customers_api_create', { intent: '创建客户', name: payload.name })
    return normalizeCustomer(await adminRequest<CustomerRecord>({ url: '/customers', method: 'POST', data: payload }))
  },

  /** 更新客户基础信息。 */
  async update(customerId: string, payload: UpdateCustomerPayload): Promise<CustomerRecord> {
    logInfo('customers_api_update', { intent: '更新客户基础信息', customerId })
    return normalizeCustomer(
      await adminRequest<CustomerRecord>({ url: `/customers/${customerId}`, method: 'PATCH', data: payload }),
    )
  },

  /** 停用客户，服务端负责校验停用护栏。 */
  async disable(customerId: string): Promise<CustomerRecord> {
    logInfo('customers_api_disable', { intent: '停用客户并触发后端护栏校验', customerId })
    return normalizeCustomer(
      await adminRequest<CustomerRecord>({ url: `/customers/${customerId}/disable`, method: 'POST' }),
    )
  },

  /** 重新启用客户。 */
  async enable(customerId: string): Promise<CustomerRecord> {
    logInfo('customers_api_enable', { intent: '重新启用客户', customerId })
    return normalizeCustomer(
      await adminRequest<CustomerRecord>({ url: `/customers/${customerId}/enable`, method: 'POST' }),
    )
  },
}
