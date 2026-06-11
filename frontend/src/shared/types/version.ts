import type { ReleaseChannel, VersionState } from './enums'

/** 版本兼容范围，对应 UI §6.4 与 manifest 展示。 */
export interface VersionCompatRange {
  min: string
  max: string
}

/** 数据库迁移检测结果，P11 增补字段用于发布前风险提示。 */
export interface DbMigrationInfo {
  present: boolean
  fromSchema?: number
  toSchema?: number
  reversible: boolean
  scriptCount: number
}

/** 升级包元数据，对应 UI §6.4。 */
export interface UpgradePackageMeta {
  packageId: string
  fileName: string
  sizeBytes: number
  sha256: string
  signature: string
  dbMigration?: DbMigrationInfo
  uploadedBy: string
  uploadedAt: string
}

/** 版本记录，对应 UI §6.4，并提供 snake_case 只读别名用于契约追溯。 */
export interface VersionRecord {
  versionId: string
  productId: string
  productCode?: string
  productName: string
  version: string
  releaseSequence: number
  release_sequence?: number
  releaseDate: string
  releaseNotes?: string
  channel: ReleaseChannel
  compatRange: VersionCompatRange
  rollbackAllowed: boolean
  rollback_allowed?: boolean
  requiresEntitlement?: boolean
  state: VersionState
  package?: UpgradePackageMeta
}

/** 升级包签名结果 DTO，对应 P11 要求的 dbMigration 字段。 */
export interface PackageSignResultDTO {
  packageId: string
  productId?: string
  fileSize: number
  checksum: {
    algorithm: 'SHA-256'
    value: string
  }
  manifestSigned: boolean
  signatureAlgorithm: 'Ed25519'
  releaseSequence: number
  release_sequence?: number
  dbMigration: DbMigrationInfo
  auditId: string
}

/** manifest 校验状态，供 ManifestPanel 和版本详情复用。 */
export interface ManifestCheckState {
  checksum: boolean
  signature: boolean
  compat: boolean
}
