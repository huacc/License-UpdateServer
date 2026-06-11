import type {
  LicenseBadgeState,
  SignatureBadgeState,
  VersionBadgeState,
} from '@/shared/components/StatusBadge/StatusBadge'

/** 管理面统一响应包络，对齐 P9 admin_v1 实现。 */
export interface AdminResponse<TData> {
  success: boolean
  data: TData
  message: string
  requestId: string
}

/** 管理面分页数据结构。 */
export interface AdminPage<TItem> {
  items: TItem[]
  total: number
  page: number
  pageSize: number
}

/** 客户基础视图模型。 */
export interface CustomerDTO {
  id: string
  name: string
  customerType?: 'end_customer' | 'channel' | 'sales'
  parentCustomerId?: string
  parentCustomerName?: string
  contact?: string
  note?: string
  status: 'active' | 'disabled'
  instanceCount: number
  productCount?: number
  createdAt: string
}

/** 产品主数据视图模型。 */
export interface ProductDTO {
  id: string
  code: string
  name: string
  description?: string
  status: 'active' | 'disabled'
  createdAt: string
  updatedAt?: string
}

/** 实例列表和详情基础视图模型。 */
export interface InstanceDTO {
  id: string
  customerId: string
  customerName: string
  customerType?: 'end_customer' | 'channel' | 'sales'
  ownerCustomerId?: string
  ownerCustomerName?: string
  productId?: string
  productCode?: string
  productName?: string
  name: string
  environment: 'prod' | 'staging' | 'internal' | 'dr'
  status: 'active' | 'inactive' | 'disabled'
  contact?: string
  note?: string
  currentVersion?: string
  lastHeartbeatAt?: string
  machineFingerprintHash?: string
  license?: {
    id: string
    state: LicenseBadgeState
    expiresAt: string
  }
}

/** License 台账视图模型。 */
export interface LicenseDTO {
  id: string
  customerId?: string
  customerName: string
  ownerCustomerId?: string
  ownerCustomerName?: string
  customerProductBindingId?: string
  productId?: string
  productCode?: string
  productName?: string
  instanceId?: string
  instanceName: string
  edition: 'trial' | 'standard' | 'enterprise'
  state: LicenseBadgeState
  expiresAt: string
  keyId: string
  signature: SignatureBadgeState
}

/** 版本发布视图模型。 */
export interface VersionDTO {
  id: string
  productId?: string
  productCode?: string
  productName?: string
  version: string
  platform: string
  channel: 'stable' | 'beta' | 'internal'
  state: VersionBadgeState
  releaseSequence: number
  checksumSha256?: string
  rollbackAllowed: boolean
}

/** 审计日志视图模型。 */
export interface AuditDTO {
  id: string
  requestId?: string
  actor: string
  actionType: string
  result: 'success' | 'failed'
  customer?: { id: string; name: string }
  instance?: { id: string; name: string }
  licenseId?: string
  versionId?: string
  version?: string
  ip?: string
  paramsDigest?: string
  durationMs?: number
  failReason?: string
  createdAt: string
}

/** 管理面健康检查视图模型。 */
export interface HealthDTO {
  status: 'ok' | 'error' | 'degraded'
  environment: string
  serverTime: string
  service: {
    status: 'up' | 'down'
    uptimeDays: number
  }
  database: {
    connected: boolean
    latencyMs: number
    pool?: string
  }
  storage: {
    writable: boolean
    freeBytes: number
    path: string
  }
  recentFailures: {
    count: number
    window: string
    samples: string[]
  }
  keystore: {
    loaded: boolean
    keyId: string
  }
  checks: Array<{
    name: string
    status: 'ok' | 'error' | 'warn'
    detail: string
  }>
}

/** 管理面失败响应包络，兼容 P9 后端错误响应与 UI 错误码展示。 */
export interface AdminErrorResponse {
  success: false
  errorCode: string
  errorMessage?: string
  message?: string
  requestId: string
}

export type { AuditEntry } from './audit'
export type { CustomerRecord, InstanceDetailData, InstanceRecord } from './customer'
export type {
  AuditResult,
  Edition,
  FeatureFlag,
  InstanceCredentialStatus,
  InstanceState,
  LicenseState,
  MachineCodeVerdict,
  ReleaseChannel,
  SignatureState,
  VersionState,
} from './enums'
export type {
  IssueLicenseForm,
  LicenseDownloadDTO,
  LicenseIssueResultDTO,
  LicenseRecord,
  MachineCodeParseDTO,
} from './license'
export type { ProductRecord, ProductStatus } from './product'
export type { FingerprintDisplay, MaskedSecret } from './security'
export type { DbMigrationInfo, PackageSignResultDTO, UpgradePackageMeta, VersionRecord } from './version'
