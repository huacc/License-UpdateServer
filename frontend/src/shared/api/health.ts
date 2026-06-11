import type { HealthDTO } from '@/shared/types/api'
import { logInfo } from '@/shared/utils/logger'

import { adminRequest } from './client'
import { normalizeHealth } from './normalizers'

/** 健康检查 API。 */
export const healthApi = {
  /** 获取服务健康检查结果。 */
  async get(): Promise<HealthDTO> {
    logInfo('health_api_get', { intent: '获取服务健康检查结果' })
    return normalizeHealth(await adminRequest<HealthDTO>({ url: '/health', method: 'GET' }))
  },
}
