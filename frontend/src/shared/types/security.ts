/** 脱敏凭据类型，前端 DTO 只能接收脱敏值，不能承载明文密钥或明文 token。 */
export interface MaskedSecret {
  maskedValue: string
  visibleSuffix: string
  copyable: boolean
  issuedAt?: string
  expiresAt?: string
}

/** 指纹摘要展示模型，UI 只展示前缀或摘要，不展示完整敏感原文。 */
export interface FingerprintDisplay {
  fingerprintHash: string
  fingerprintSchemaVersion: string
  visiblePrefix: string
}

/** 私钥、签名和摘要算法标识，前端只展示算法名。 */
export type CryptoAlgorithm = 'Ed25519' | 'SHA-256'
