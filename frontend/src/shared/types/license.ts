import type { Edition, FeatureFlag, LicenseState, MachineCodeVerdict } from './enums'

/** License 台账记录，对应 UI §6.3。 */
export interface LicenseRecord {
  licenseId: string
  customerId: string
  customerName: string
  ownerCustomerId?: string
  ownerCustomerName?: string
  customerProductBindingId?: string
  productId: string
  productCode?: string
  productName: string
  instanceId: string
  instanceName: string
  edition: Edition
  issuedAt: string
  expiresAt: string
  maxUsers: number
  features: FeatureFlag[]
  machineFingerprintHash: string
  leaseRequired: boolean
  signatureAlgorithm: 'Ed25519'
  state: LicenseState
  daysRemaining: number
}

/** 机器码解析结果，对应 UI §5.2 与 §9.3。 */
export interface MachineCodeParseDTO {
  instanceId?: string
  fingerprintHash?: string
  factorHashes?: Record<string, string>
  factorCount?: number
  platform?: string
  generatedAt?: string
  verdict: MachineCodeVerdict
  fingerprintSchemaVersion?: string
  privacyCheck?: 'passed' | 'failed'
}

/** License 签发表单结构，对应 UI §6.3。 */
export interface IssueLicenseForm {
  mode: 'online' | 'offline'
  customerId: string
  productId?: string
  instanceId: string
  edition: Edition
  validFrom: string
  validUntil: string
  maxUsers: number
  features: FeatureFlag[]
  leaseRequired: boolean
  machineCodeFile?: File
  machineCode?: string | Record<string, unknown>
  machineCodeVerdict?: MachineCodeVerdict
  degradationPolicy?: {
    mode: 'online' | 'offline'
    expiringSoonDays: number
    leaseIntervalHours: number
    gracePeriodHours: number
    graceMaxConcurrency: number
    graceDailyTranslationLimit: number
    restrictedOnGraceEnd: boolean
  }
}

/** License 签发结果 DTO，供在线签发和离线签发 API 共享。 */
export interface LicenseIssueResultDTO {
  licenseId: string
  signed: boolean
  signatureAlgorithm: 'Ed25519'
  downloadUrl: string
  auditId: string
}

/** License 下载结果 DTO，内容必须是后端签名后的授权文件载荷。 */
export interface LicenseDownloadDTO {
  licenseId: string
  signedPayload: Record<string, unknown>
}
