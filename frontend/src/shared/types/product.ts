/** 产品状态，停用产品不影响历史 License 与版本追溯。 */
export type ProductStatus = 'active' | 'disabled'

/** 产品主数据记录，用于实例、License 与版本的产品维度隔离。 */
export interface ProductRecord {
  id: string
  code: string
  name: string
  description?: string
  status: ProductStatus
  createdAt: string
  updatedAt?: string
}
