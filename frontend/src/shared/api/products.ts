import type { AdminPage } from '@/shared/types/api'
import type { ProductRecord, ProductStatus } from '@/shared/types/product'
import { logInfo } from '@/shared/utils/logger'

import { adminRequest } from './client'
import { normalizePage, normalizeProduct, toBackendPageParams } from './normalizers'

/** 产品查询参数。 */
export interface ProductQuery {
  page?: number
  pageSize?: number
  keyword?: string
  status?: ProductStatus
}

/** 创建产品请求体。 */
export type CreateProductPayload = Pick<ProductRecord, 'code' | 'name'> & Partial<Pick<ProductRecord, 'description'>>

/** 更新产品请求体。 */
export type UpdateProductPayload = Partial<Pick<ProductRecord, 'code' | 'name' | 'description'>>

/** 产品管理 API。 */
export const productsApi = {
  /** 查询产品分页列表。 */
  async list(params?: ProductQuery): Promise<AdminPage<ProductRecord>> {
    logInfo('products_api_list', { intent: '查询产品分页列表' })
    const page = await adminRequest<AdminPage<ProductRecord>>({
      url: '/products',
      method: 'GET',
      params: toBackendPageParams(params),
    })
    return normalizePage(page, normalizeProduct)
  },

  /** 创建产品。 */
  async create(payload: CreateProductPayload): Promise<ProductRecord> {
    logInfo('products_api_create', { intent: '创建产品', code: payload.code })
    return normalizeProduct(await adminRequest<ProductRecord>({ url: '/products', method: 'POST', data: payload }))
  },

  /** 更新产品。 */
  async update(productId: string, payload: UpdateProductPayload): Promise<ProductRecord> {
    logInfo('products_api_update', { intent: '更新产品', productId })
    return normalizeProduct(
      await adminRequest<ProductRecord>({ url: `/products/${productId}`, method: 'PATCH', data: payload }),
    )
  },

  /** 停用产品。 */
  async disable(productId: string): Promise<ProductRecord> {
    logInfo('products_api_disable', { intent: '停用产品', productId })
    return normalizeProduct(
      await adminRequest<ProductRecord>({ url: `/products/${productId}/disable`, method: 'POST' }),
    )
  },

  /** 启用产品。 */
  async enable(productId: string): Promise<ProductRecord> {
    logInfo('products_api_enable', { intent: '启用产品', productId })
    return normalizeProduct(await adminRequest<ProductRecord>({ url: `/products/${productId}/enable`, method: 'POST' }))
  },
}
