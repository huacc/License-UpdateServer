import type { AdminPage } from '@/shared/types/api'
import type { PackageSignResultDTO, VersionRecord } from '@/shared/types/version'
import { logInfo } from '@/shared/utils/logger'

import { adminRequest } from './client'
import { normalizePackageSignResult, normalizePage, normalizeVersion, toBackendPageParams } from './normalizers'

/** 版本查询参数。 */
export interface VersionQuery {
  page?: number
  pageSize?: number
  productId?: string
  channel?: VersionRecord['channel']
  state?: VersionRecord['state']
}

/** 创建版本请求体。 */
export interface CreateVersionPayload {
  productId?: string
  version: string
  channel: VersionRecord['channel']
  compatRange: VersionRecord['compatRange']
  rollbackAllowed: boolean
  releaseNotes?: string
  requiresEntitlement?: boolean
  dbMigration?: {
    migrates: boolean
    fromSchema?: number
    toSchema?: number
    reversible: boolean
    requiresDowntime: boolean
    notes?: string
  }
}

/** 上传升级包请求体，P11 阶段用结构化对象承载文件元信息。 */
export interface UploadPackagePayload {
  file?: File
  fileName: string
  sizeBytes: number
  sha256: string
  dbMigrationScriptNames?: string[]
  migrationsIncluded?: boolean
  migrationCount?: number
}

/** 将 UI 版本草稿转换为后端真实创建 DTO。 */
function toBackendCreateVersion(payload: CreateVersionPayload) {
  return {
    productId: payload.productId,
    version: payload.version,
    platform: 'windows',
    minUpgradableVersion: payload.compatRange.min,
    maxUpgradableVersion: payload.compatRange.max,
    channel: payload.channel,
    releaseNotes: payload.releaseNotes,
    requiresFeature: payload.requiresEntitlement ? 'advanced_model' : undefined,
    rollbackAllowed: payload.rollbackAllowed,
    dbMigration: payload.dbMigration,
  }
}

/** 版本发布 API。 */
export const versionsApi = {
  /** 查询版本分页列表。 */
  async list(params?: VersionQuery): Promise<AdminPage<VersionRecord>> {
    logInfo('versions_api_list', { intent: '查询版本分页列表' })
    const backendParams = toBackendPageParams(params)
    if (params?.productId) {
      backendParams.product_id = params.productId
      delete backendParams.productId
    }
    const page = await adminRequest<AdminPage<VersionRecord>>({
      url: '/versions',
      method: 'GET',
      params: backendParams,
    })
    return normalizePage(page, normalizeVersion)
  },

  /** 创建草稿版本。 */
  async create(payload: CreateVersionPayload): Promise<VersionRecord> {
    logInfo('versions_api_create', { intent: '创建草稿版本', version: payload.version })
    return normalizeVersion(
      await adminRequest<VersionRecord>({ url: '/versions', method: 'POST', data: toBackendCreateVersion(payload) }),
    )
  },

  /** 上传升级包并触发后台签名、checksum 和数据库迁移检测。 */
  async uploadPackage(versionId: string, payload: UploadPackagePayload): Promise<PackageSignResultDTO> {
    logInfo('versions_api_upload_package', { intent: '上传升级包并请求后台签名', versionId })
    const body = new FormData()
    body.append(
      'file',
      payload.file ?? new File([payload.sha256], payload.fileName, { type: 'application/octet-stream' }),
    )
    const result = await adminRequest<unknown>({ url: `/versions/${versionId}/package`, method: 'POST', data: body })
    return normalizePackageSignResult(result)
  },

  /** 发布版本。 */
  async publish(versionId: string): Promise<VersionRecord> {
    logInfo('versions_api_publish', { intent: '发布版本', versionId })
    return normalizeVersion(
      await adminRequest<VersionRecord>({ url: `/versions/${versionId}/publish`, method: 'POST' }),
    )
  },

  /** 下架版本。 */
  async unpublish(versionId: string): Promise<VersionRecord> {
    logInfo('versions_api_unpublish', { intent: '下架版本', versionId })
    return normalizeVersion(
      await adminRequest<VersionRecord>({ url: `/versions/${versionId}/unpublish`, method: 'POST' }),
    )
  },

  /** 获取版本 manifest。 */
  async getManifest(versionId: string): Promise<PackageSignResultDTO> {
    logInfo('versions_api_get_manifest', { intent: '获取版本 manifest 摘要', versionId })
    return normalizePackageSignResult(
      await adminRequest<unknown>({ url: `/versions/${versionId}/manifest`, method: 'GET' }),
    )
  },
}
