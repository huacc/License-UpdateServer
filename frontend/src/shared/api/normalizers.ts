import type { AdminPage, HealthDTO } from '@/shared/types/api'
import type { AuditAction, AuditEntry } from '@/shared/types/audit'
import type { CustomerRecord, InstanceDetailData, InstanceRecord } from '@/shared/types/customer'
import type {
  LicenseDownloadDTO,
  LicenseIssueResultDTO,
  LicenseRecord,
  MachineCodeParseDTO,
} from '@/shared/types/license'
import type { ProductRecord } from '@/shared/types/product'
import type { PackageSignResultDTO, VersionRecord } from '@/shared/types/version'

/** 后端分页查询参数，P15 真实后端使用 limit/offset，前端页面仍保留 page/pageSize。 */
export interface FrontendPageQuery {
  page?: number
  pageSize?: number
}

/** 将前端分页参数转换为后端分页参数。 */
export function toBackendPageParams<TQuery extends FrontendPageQuery>(params?: TQuery): Record<string, unknown> {
  const { page, pageSize, ...rest } = params ?? {}
  const actualPageSize = pageSize ?? 100
  const actualPage = page ?? 1
  return {
    ...rest,
    limit: actualPageSize,
    offset: Math.max(actualPage - 1, 0) * actualPageSize,
  }
}

/** 规范化分页响应，保证页面层始终读取 items/total/page/pageSize。 */
export function normalizePage<TInput, TOutput>(
  page: AdminPage<TInput>,
  mapper: (item: TInput) => TOutput,
): AdminPage<TOutput> {
  return {
    items: page.items.map(mapper),
    page: page.page,
    pageSize: page.pageSize,
    total: page.total,
  }
}

/** 把任意后端客户 DTO 归一为前端客户记录。 */
export function normalizeCustomer(item: Partial<CustomerRecord>): CustomerRecord {
  return {
    id: item.id ?? '',
    name: item.name ?? '',
    customerType: item.customerType ?? 'end_customer',
    parentCustomerId: item.parentCustomerId,
    parentCustomerName: item.parentCustomerName,
    contact: item.contact,
    note: item.note,
    status: item.status ?? 'active',
    instanceCount: item.instanceCount ?? 0,
    productCount: item.productCount ?? 0,
    createdAt: item.createdAt ?? '',
  }
}

/** 把任意后端产品 DTO 归一为前端产品记录。 */
export function normalizeProduct(item: Partial<ProductRecord>): ProductRecord {
  return {
    id: item.id ?? '',
    code: item.code ?? '',
    name: item.name ?? item.code ?? '',
    description: item.description,
    status: item.status ?? 'active',
    createdAt: item.createdAt ?? '',
    updatedAt: item.updatedAt,
  }
}

/** 把任意后端实例 DTO 归一为前端实例记录。 */
export function normalizeInstance(item: Partial<InstanceRecord> & { machineFingerprintHash?: string }): InstanceRecord {
  const fingerprintHash = item.fingerprintHash ?? item.machineFingerprintHash
  return {
    id: item.id ?? '',
    customerId: item.customerId ?? '',
    customerName: item.customerName ?? item.customerId ?? '',
    customerType: item.customerType,
    ownerCustomerId: item.ownerCustomerId,
    ownerCustomerName: item.ownerCustomerName,
    productId: item.productId ?? 'prod_merqfin',
    productCode: item.productCode,
    productName: item.productName ?? item.productId ?? 'MerqFin',
    name: item.name ?? '',
    environment: item.environment ?? 'prod',
    contact: item.contact,
    note: item.note,
    status: item.status ?? 'active',
    currentVersion: item.currentVersion ?? 'v0.0.0',
    lastHeartbeatAt: item.lastHeartbeatAt,
    fingerprintHash,
    fingerprintSchemaVersion: item.fingerprintSchemaVersion ?? '1',
    license: item.license,
    credential: item.credential ?? { status: 'missing' },
  }
}

/** 把后端实例详情补齐为详情页可直接消费的结构。 */
export function normalizeInstanceDetail(
  item: Partial<InstanceDetailData> & { machineFingerprintHash?: string },
): InstanceDetailData {
  const instance = normalizeInstance(item)
  const now = new Date().toISOString()
  return {
    ...instance,
    auditRequestId: item.auditRequestId,
    leaseVersion: item.leaseVersion ?? item.runtime?.leaseVersion ?? 0,
    trustedServerTime: item.trustedServerTime ?? now,
    currentLicense: item.currentLicense ?? null,
    machineBinding:
      item.machineBinding ??
      (instance.fingerprintHash
        ? {
            fingerprintDigest: instance.fingerprintHash,
            fingerprintSchemaVersion: instance.fingerprintSchemaVersion,
            fingerprintDrift: false,
            lastVerifiedAt: null,
            lastVerifyResult: null,
            machineCodeImportedAt: null,
            tolerancePolicy: 'strict',
          }
        : undefined),
    runtime:
      item.runtime ??
      ({
        currentVersion: instance.currentVersion ?? 'v0.0.0',
        lastHeartbeatAt: instance.lastHeartbeatAt ?? null,
        lastLeaseAt: null,
        leaseStatus: instance.status === 'active' ? 'normal' : 'abnormal',
        leaseVersion: 0,
      } as InstanceDetailData['runtime']),
  }
}

/** 根据到期时间计算剩余天数。 */
function calculateDaysRemaining(expiresAt?: string): number {
  if (!expiresAt) {
    return 0
  }
  return Math.ceil((new Date(expiresAt).getTime() - Date.now()) / 86_400_000)
}

/** 把后端 License DTO 归一为前端台账记录。 */
export function normalizeLicense(value: unknown): LicenseRecord {
  const item = value as Partial<LicenseRecord> & { id?: string }
  return {
    licenseId: item.licenseId ?? item.id ?? '',
    customerId: item.customerId ?? '',
    customerName: item.customerName ?? item.customerId ?? '',
    ownerCustomerId: item.ownerCustomerId,
    ownerCustomerName: item.ownerCustomerName,
    customerProductBindingId: item.customerProductBindingId,
    productId: item.productId ?? 'prod_merqfin',
    productCode: item.productCode,
    productName: item.productName ?? item.productId ?? 'MerqFin',
    instanceId: item.instanceId ?? '',
    instanceName: item.instanceName ?? item.instanceId ?? '',
    edition: item.edition ?? 'enterprise',
    issuedAt: item.issuedAt ?? '',
    expiresAt: item.expiresAt ?? '',
    maxUsers: item.maxUsers ?? 0,
    features: item.features ?? [],
    machineFingerprintHash: item.machineFingerprintHash ?? '',
    leaseRequired: item.leaseRequired ?? true,
    signatureAlgorithm: item.signatureAlgorithm ?? 'Ed25519',
    state: item.state ?? 'inactive',
    daysRemaining: item.daysRemaining ?? calculateDaysRemaining(item.expiresAt),
  }
}

/** 把后端签发响应归一为签发向导结果。 */
export function normalizeIssueResult(value: unknown): LicenseIssueResultDTO {
  const data = value as {
    license?: Partial<LicenseRecord> & { id?: string }
    licenseId?: string
    downloadUrl?: string
    auditId?: string
    signed?: boolean
    signedPayload?: Record<string, unknown>
    requestId?: string
  }
  const license = normalizeLicense(data.license ?? {})
  const licenseId = data.licenseId ?? license.licenseId
  return {
    licenseId,
    signed: Boolean(data.signed ?? data.signedPayload?.signature ?? true),
    signatureAlgorithm: 'Ed25519',
    downloadUrl: data.downloadUrl ?? `/admin/api/v1/licenses/${licenseId}/download`,
    auditId: data.auditId ?? data.requestId ?? licenseId,
  }
}

/** 把后端机器码解析结果归一为前端核验卡结构。 */
export function normalizeMachineCode(
  value: Partial<MachineCodeParseDTO> & { machineFingerprintHash?: string },
): MachineCodeParseDTO {
  return {
    instanceId: value.instanceId,
    fingerprintHash: value.fingerprintHash ?? value.machineFingerprintHash,
    factorHashes: value.factorHashes,
    factorCount: value.factorCount ?? Object.keys(value.factorHashes ?? {}).length,
    platform: value.platform,
    generatedAt: value.generatedAt,
    verdict: value.verdict ?? 'valid',
    fingerprintSchemaVersion: value.fingerprintSchemaVersion ?? '1',
    privacyCheck: value.privacyCheck ?? 'passed',
  }
}

/** 把后端版本 DTO 归一为前端版本记录。 */
export function normalizeVersion(value: unknown): VersionRecord {
  const item = value as Partial<VersionRecord> & Record<string, unknown>
  const id = String(item.versionId ?? item.id ?? '')
  const releaseSequence = Number(item.releaseSequence ?? item.release_sequence ?? 0)
  const checksum = typeof item.checksumSha256 === 'string' ? item.checksumSha256 : undefined
  const rawState = String(item.state ?? '')
  const compatRange = (item.compatRange ?? {}) as Partial<VersionRecord['compatRange']>
  return {
    versionId: id,
    productId: String(item.productId ?? 'prod_merqfin'),
    productCode: typeof item.productCode === 'string' ? item.productCode : undefined,
    productName: String(item.productName ?? item.productId ?? 'MerqFin'),
    version: String(item.version ?? ''),
    releaseSequence,
    release_sequence: releaseSequence,
    releaseDate: String(item.uploadedAt ?? item.createdAt ?? ''),
    releaseNotes: typeof item.releaseNotes === 'string' ? item.releaseNotes : undefined,
    channel: (item.channel as VersionRecord['channel']) ?? 'stable',
    compatRange: {
      min: String(item.minUpgradableVersion ?? compatRange.min ?? ''),
      max: String(item.maxUpgradableVersion ?? compatRange.max ?? ''),
    },
    rollbackAllowed: Boolean(item.rollbackAllowed),
    rollback_allowed: Boolean(item.rollbackAllowed),
    requiresEntitlement: Boolean(item.requiresEntitlement ?? item.requiresFeature),
    state:
      rawState === 'published'
        ? 'published'
        : rawState === 'archived' || rawState === 'unpublished'
          ? 'archived'
          : rawState === 'ready' || rawState === 'processing'
            ? rawState
            : 'draft',
    package: checksum
      ? {
          packageId: `pkg_${id}`,
          fileName: String(item.fileName ?? `${item.version}.pkg`),
          sizeBytes: Number(item.size ?? 0),
          sha256: checksum,
          signature: JSON.stringify(item.signedManifest ?? {}),
          dbMigration: normalizeDbMigration(item.dbMigration),
          uploadedBy: String(item.uploadedBy ?? ''),
          uploadedAt: String(item.uploadedAt ?? ''),
        }
      : undefined,
  }
}

/** 规范化数据库迁移摘要。 */
function normalizeDbMigration(value: unknown): PackageSignResultDTO['dbMigration'] {
  const data = (value ?? {}) as Record<string, unknown>
  return {
    present: Boolean(data.present ?? data.migrates),
    fromSchema: Number(data.fromSchema ?? data.from_schema ?? 0) || undefined,
    toSchema: Number(data.toSchema ?? data.to_schema ?? 0) || undefined,
    reversible: Boolean(data.reversible),
    scriptCount: Number(data.scriptCount ?? data.script_count ?? 0),
  }
}

/** 把版本响应归一为上传签名结果。 */
export function normalizePackageSignResult(value: unknown): PackageSignResultDTO {
  const data = value as Record<string, unknown>
  const version = normalizeVersion(data)
  const signedManifest = (data.signedManifest ?? {}) as Record<string, unknown>
  const checksum = String(data.checksumSha256 ?? signedManifest.checksum_sha256 ?? '')
  return {
    packageId: `pkg_${version.versionId}`,
    fileSize: Number(data.size ?? 0),
    checksum: { algorithm: 'SHA-256', value: checksum },
    manifestSigned: Boolean(data.signedManifest ?? signedManifest.signature),
    signatureAlgorithm: 'Ed25519',
    releaseSequence: version.releaseSequence,
    release_sequence: version.releaseSequence,
    dbMigration: normalizeDbMigration(data.dbMigration ?? signedManifest.db_migration),
    auditId: version.versionId,
  }
}

/** 把后端审计 DTO 归一为前端审计记录。 */
export function normalizeAudit(value: unknown): AuditEntry {
  const item = value as Partial<AuditEntry> & Record<string, unknown>
  const action = String(item.action ?? item.actionType ?? 'api.auth_failed') as AuditAction
  const rawResult = String(item.result ?? '')
  return {
    id: String(item.id ?? ''),
    requestId: String(item.requestId ?? item.id ?? ''),
    occurredAt: String(item.occurredAt ?? item.createdAt ?? ''),
    operator: String(item.operator ?? item.actor ?? 'system'),
    action,
    customerId: item.customerId as string | undefined,
    customerName: item.customerName as string | undefined,
    instanceId: item.instanceId as string | undefined,
    instanceName: item.instanceName as string | undefined,
    licenseId: item.licenseId as string | undefined,
    versionId: item.versionId as string | undefined,
    version: item.version as string | undefined,
    result: rawResult === 'failure' || rawResult === 'failed' ? 'failure' : 'success',
    ip: item.ip as string | undefined,
    paramsDigest: item.paramsDigest as string | undefined,
    durationMs: item.durationMs as number | undefined,
    failureReason: (item.failureReason ?? item.failReason) as string | undefined,
  }
}

/** 把后端轻量健康数据补齐为健康页完整视图模型。 */
export function normalizeHealth(data: Partial<HealthDTO>): HealthDTO {
  const checks = data.checks ?? []
  const findCheck = (name: string) => checks.find((item) => item.name === name)
  const database = findCheck('database')
  const storage = findCheck('storage')
  const failures = findCheck('recentFailures')
  const keystore = findCheck('keystore')
  return {
    status: data.status ?? 'error',
    environment: data.environment ?? 'unknown',
    serverTime: data.serverTime ?? new Date().toISOString(),
    service: data.service ?? { status: data.status === 'error' ? 'down' : 'up', uptimeDays: 0 },
    database: data.database ?? { connected: database?.status === 'ok', latencyMs: 0, pool: database?.detail },
    storage: data.storage ?? { writable: storage?.status === 'ok', freeBytes: 0, path: storage?.detail ?? '' },
    recentFailures: data.recentFailures ?? {
      count: Number(failures?.detail ?? 0),
      samples: [],
      window: '24h',
    },
    keystore: data.keystore ?? { loaded: keystore?.status === 'ok', keyId: keystore?.detail ?? '' },
    checks,
  }
}

/** 归一化 License 下载结果。 */
export function normalizeLicenseDownload(value: Partial<LicenseDownloadDTO>): LicenseDownloadDTO {
  return {
    licenseId: value.licenseId ?? '',
    signedPayload: value.signedPayload ?? {},
  }
}
