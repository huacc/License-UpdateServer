/** 授权版本枚举，严格对应 UI 设计文档 6.1。 */
export const editions = ['trial', 'standard', 'enterprise'] as const
export type Edition = (typeof editions)[number]

/** License 状态枚举，用于台账、详情页和专业状态徽标。 */
export const licenseStates = ['issued', 'valid', 'expiring_soon', 'expired', 'revoked', 'inactive', 'leased'] as const
export type LicenseState = (typeof licenseStates)[number]

/** 实例状态枚举，停用实例不等同于删除。 */
export const instanceStates = ['active', 'inactive', 'disabled'] as const
export type InstanceState = (typeof instanceStates)[number]

/** 版本发布状态枚举，对齐后端 draft → processing → ready → published → archived 状态机。 */
export const versionStates = ['draft', 'processing', 'ready', 'published', 'archived'] as const
export type VersionState = (typeof versionStates)[number]

/** 发布通道枚举。 */
export const releaseChannels = ['stable', 'beta', 'internal'] as const
export type ReleaseChannel = (typeof releaseChannels)[number]

/** 审计结果枚举。 */
export const auditResults = ['success', 'failure'] as const
export type AuditResult = (typeof auditResults)[number]

/** License 功能开关枚举。 */
export const featureFlags = ['advanced_model', 'batch_translation', 'termbase_export', 'custom_prompt'] as const
export type FeatureFlag = (typeof featureFlags)[number]

/** 签名状态枚举，前端只展示算法与签名结果，不接收私钥材料。 */
export const signatureStates = ['signed', 'unsigned', 'missing'] as const
export type SignatureState = (typeof signatureStates)[number]

/** 实例凭据状态枚举，用于 instance_token 生命周期展示与危险操作护栏。 */
export const instanceCredentialStatuses = ['active', 'grace', 'revoked', 'expired', 'missing'] as const
export type InstanceCredentialStatus = (typeof instanceCredentialStatuses)[number]

/** 机器码校验结果枚举。 */
export const machineCodeVerdicts = ['valid', 'format_error', 'instance_mismatch', 'stale'] as const
export type MachineCodeVerdict = (typeof machineCodeVerdicts)[number]
