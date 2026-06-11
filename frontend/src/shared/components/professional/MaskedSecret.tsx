import './professional.css'

import { Button, Tooltip } from 'antd'
import { Copy } from 'lucide-react'

import { logError, logInfo } from '@/shared/utils/logger'

import { maskSecretValue } from './utils'

/** 脱敏凭据组件入参，明文仅用于复制，不进入 DOM、title 或日志。 */
export interface MaskedSecretProps {
  value: string
  visibleSuffix?: number
  copyable?: boolean
  className?: string
}

/** 渲染脱敏凭据，支持复制但不支持明文展开。 */
export function MaskedSecret({ value, visibleSuffix = 4, copyable = true, className }: MaskedSecretProps) {
  const maskedValue = maskSecretValue(value, visibleSuffix)

  /** 复制完整凭据到剪贴板，日志只记录动作意图，不记录敏感明文。 */
  const handleCopy = async () => {
    try {
      await navigator.clipboard?.writeText(value)
      logInfo('masked_secret_copy', { intent: '复制脱敏凭据的完整值到剪贴板' })
    } catch (error) {
      logError('masked_secret_copy_failed', { intent: '复制脱敏凭据失败', message: String(error) })
    }
  }

  return (
    <span className={`masked-secret ${className ?? ''}`.trim()}>
      <span className="masked-secret__value">{maskedValue}</span>
      {copyable && (
        <Tooltip title="复制">
          <Button
            aria-label="复制脱敏凭据"
            className="masked-secret__copy"
            icon={<Copy size={14} />}
            onClick={handleCopy}
            size="small"
            type="text"
          />
        </Tooltip>
      )}
    </span>
  )
}
