import type { AdminPage } from '@/shared/types/api'
import type {
  IssueLicenseForm,
  LicenseDownloadDTO,
  LicenseIssueResultDTO,
  LicenseRecord,
  MachineCodeParseDTO,
} from '@/shared/types/license'
import { logInfo } from '@/shared/utils/logger'

import { adminRequest } from './client'
import {
  normalizeIssueResult,
  normalizeLicense,
  normalizeLicenseDownload,
  normalizeMachineCode,
  normalizePage,
  toBackendPageParams,
} from './normalizers'

/** License 查询参数。 */
export interface LicenseQuery {
  page?: number
  pageSize?: number
  customerId?: string
  productId?: string
  ownerCustomerId?: string
  instanceId?: string
  state?: LicenseRecord['state']
}

/** License 吊销请求体。 */
export interface RevokeLicensePayload {
  reason: string
}

/** 将 UI 降级策略转换为后端契约 snake_case 字段。 */
function toBackendDegradationPolicy(payload: IssueLicenseForm) {
  const policy = payload.degradationPolicy
  if (!policy) {
    return undefined
  }
  return {
    mode: policy.mode,
    expiring_soon_days: policy.expiringSoonDays,
    grace_max_concurrency: policy.graceMaxConcurrency,
    grace_daily_translation_limit: policy.graceDailyTranslationLimit,
    restricted_on_grace_end: policy.restrictedOnGraceEnd,
  }
}

/** 将签发向导表单转换为真实后端在线签发 DTO。 */
function toBackendIssuePayload(payload: IssueLicenseForm) {
  return {
    customerId: payload.customerId,
    productId: payload.productId,
    instanceId: payload.instanceId,
    edition: payload.edition,
    expiresAt: `${payload.validUntil}T23:59:59Z`,
    maxUsers: payload.maxUsers,
    features: payload.features,
    leaseRequired: payload.leaseRequired,
    leaseIntervalHours: payload.degradationPolicy?.leaseIntervalHours,
    gracePeriodHours: payload.degradationPolicy?.gracePeriodHours,
    degradationPolicy: toBackendDegradationPolicy(payload),
  }
}

/** 将签发向导表单转换为真实后端离线签发 DTO。 */
function toBackendOfflineIssuePayload(payload: IssueLicenseForm) {
  return {
    machineCode: payload.machineCode ?? '{}',
    edition: payload.edition,
    expiresAt: `${payload.validUntil}T23:59:59Z`,
    maxUsers: payload.maxUsers,
    features: payload.features,
    gracePeriodHours: payload.degradationPolicy?.gracePeriodHours,
    degradationPolicy: toBackendDegradationPolicy(payload),
  }
}

/** License 管理 API。 */
export const licensesApi = {
  /** 查询 License 台账。 */
  async list(params?: LicenseQuery): Promise<AdminPage<LicenseRecord>> {
    logInfo('licenses_api_list', { intent: '查询 License 台账' })
    const backendParams = toBackendPageParams(params)
    if (params?.customerId) {
      backendParams.customer_id = params.customerId
      delete backendParams.customerId
    }
    if (params?.productId) {
      backendParams.product_id = params.productId
      delete backendParams.productId
    }
    if (params?.ownerCustomerId) {
      backendParams.owner_customer_id = params.ownerCustomerId
      delete backendParams.ownerCustomerId
    }
    if (params?.instanceId) {
      backendParams.instance_id = params.instanceId
      delete backendParams.instanceId
    }
    const page = await adminRequest<AdminPage<LicenseRecord>>({
      url: '/licenses',
      method: 'GET',
      params: backendParams,
    })
    return normalizePage(page, normalizeLicense)
  },

  /** 解析机器码文件内容。 */
  async parseMachineCode(payload: { content: string; fileName?: string }): Promise<MachineCodeParseDTO> {
    logInfo('licenses_api_parse_machine_code', { intent: '解析机器码并返回指纹摘要', fileName: payload.fileName })
    const result = await adminRequest<MachineCodeParseDTO>({
      url: '/licenses/machine-code/parse',
      method: 'POST',
      data: { machineCode: payload.content },
    })
    return normalizeMachineCode(result)
  },

  /** 在线签发 License。 */
  async issue(payload: IssueLicenseForm): Promise<LicenseIssueResultDTO> {
    logInfo('licenses_api_issue', { intent: '在线签发 License', instanceId: payload.instanceId })
    return normalizeIssueResult(
      await adminRequest<unknown>({ url: '/licenses/issue', method: 'POST', data: toBackendIssuePayload(payload) }),
    )
  },

  /** 离线签发 License。 */
  async issueOffline(payload: IssueLicenseForm): Promise<LicenseIssueResultDTO> {
    logInfo('licenses_api_issue_offline', { intent: '离线签发 License', instanceId: payload.instanceId })
    return normalizeIssueResult(
      await adminRequest<unknown>({
        url: '/licenses/offline-issue',
        method: 'POST',
        data: toBackendOfflineIssuePayload(payload),
      }),
    )
  },

  /** 吊销 License。 */
  async revoke(licenseId: string, payload: RevokeLicensePayload): Promise<LicenseRecord> {
    logInfo('licenses_api_revoke', { intent: '吊销 License 并保留审计链路', licenseId })
    const result = await adminRequest<{ license?: LicenseRecord } | LicenseRecord>({
      url: `/licenses/${licenseId}/revoke`,
      method: 'POST',
      data: payload,
    })
    return normalizeLicense('license' in result && result.license ? result.license : result)
  },

  /** 下载已签名 License 文件。 */
  async download(licenseId: string): Promise<LicenseDownloadDTO> {
    logInfo('licenses_api_download', { intent: '下载已签名 License 文件', licenseId })
    return normalizeLicenseDownload(
      await adminRequest<LicenseDownloadDTO>({ url: `/licenses/${licenseId}/download`, method: 'GET' }),
    )
  },
}
