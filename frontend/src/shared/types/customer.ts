import type { Edition, FeatureFlag, InstanceCredentialStatus, InstanceState, LicenseState } from './enums'
import type { MaskedSecret } from './security'

/** 客户状态，停用不等于删除，后续 License 与审计仍需保留追溯链。 */
export type CustomerStatus = 'active' | 'disabled'

/** 客户角色，最终客户可绑定到渠道或销售，渠道与销售同级。 */
export type CustomerType = 'end_customer' | 'channel' | 'sales'

/** 客户列表与详情通用数据结构，对应 UI 设计文档 6.2。 */
export interface CustomerRecord {
  id: string
  name: string
  customerType: CustomerType
  parentCustomerId?: string
  parentCustomerName?: string
  contact?: string
  note?: string
  status: CustomerStatus
  instanceCount: number
  productCount: number
  createdAt: string
}

/** 实例绑定的 License 摘要，对应实例列表中的授权状态展示。 */
export interface InstanceLicenseSummary {
  licenseId: string
  state: LicenseState
  edition: Edition
  validUntil: string
  daysRemaining: number
  leaseExpiresAt?: string
}

/** 实例 token 凭据摘要，管理面只展示状态和脱敏摘要，不接收明文 token。 */
export interface InstanceCredentialSummary {
  status: InstanceCredentialStatus
  instanceToken?: MaskedSecret
  issuedAt?: string
  expiresAt?: string
  lastRotatedAt?: string
}

/** 实例列表数据结构，对齐 UI 设计文档 6.2，并补齐指纹 schema 版本字段。 */
export interface InstanceRecord {
  id: string
  customerId: string
  customerName: string
  customerType?: CustomerType
  ownerCustomerId?: string
  ownerCustomerName?: string
  productId: string
  productCode?: string
  productName: string
  name: string
  environment: 'prod' | 'staging' | 'internal' | 'dr'
  contact?: string
  note?: string
  status: InstanceState
  currentVersion?: string
  lastHeartbeatAt?: string
  fingerprintHash?: string
  fingerprintSchemaVersion: string
  license?: InstanceLicenseSummary
  credential: InstanceCredentialSummary
}

/** 实例详情页的当前 License 明细，只展示算法名，不展示密钥材料。 */
export interface InstanceCurrentLicenseDetail {
  licenseId: string
  state: LicenseState
  edition: Edition
  issuedAt: string
  expiresAt: string
  daysRemaining: number
  maxUsers: number
  features: FeatureFlag[]
  signatureAlgorithm: 'Ed25519'
}

/** 实例详情页机器绑定信息，指纹仅用于摘要展示，不提供完整值复制入口。 */
export interface InstanceMachineBinding {
  fingerprintDigest: string
  fingerprintSchemaVersion: string
  tolerancePolicy: string
  lastVerifiedAt: string | null
  lastVerifyResult: 'pass' | 'fail' | null
  machineCodeImportedAt: string | null
  fingerprintDrift: boolean
}

/** 实例运行态信息，心跳与租约均使用服务端可信时间进行展示。 */
export interface InstanceRuntimeInfo {
  currentVersion: string
  lastHeartbeatAt: string | null
  leaseVersion: number
  lastLeaseAt: string | null
  leaseStatus: 'normal' | 'abnormal' | 'revoked'
}

/** 实例详情数据结构，供 P12 实例详情页直接复用。 */
export interface InstanceDetailData extends InstanceRecord {
  auditRequestId?: string
  leaseVersion?: number
  trustedServerTime?: string
  currentLicense?: InstanceCurrentLicenseDetail | null
  machineBinding?: InstanceMachineBinding
  runtime?: InstanceRuntimeInfo
}
