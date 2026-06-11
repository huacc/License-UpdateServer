import './professional.css'

import { Alert, Descriptions } from 'antd'
import { Cpu, FileWarning, ShieldCheck } from 'lucide-react'

import type { MachineCodeVerdict } from '@/shared/types/enums'
import type { MachineCodeParseDTO } from '@/shared/types/license'
import { formatDateTime, formatFingerprintDigest } from '@/shared/utils/time'

/** 机器码核验卡入参，对齐 UI 设计文档 5.2 与 8.2。 */
export interface MachineCodeVerifyCardProps {
  fileName?: string
  parse?: Omit<MachineCodeParseDTO, 'verdict'>
  verdict?: MachineCodeVerdict
  selectedInstanceId?: string
  fingerprintHash?: string
  instanceId?: string
  platform?: string
  valid?: boolean
  parseError?: string
}

/** 机器码核验展示模型。 */
interface MachineCodeViewModel {
  verdict: MachineCodeVerdict
  parsed: Omit<MachineCodeParseDTO, 'verdict'>
  alertType: 'success' | 'warning' | 'error'
  title: string
  description: string
}

/** 将 UI 设计文档 5.2 和 8.2 两套入参归一为同一展示模型。 */
function resolveMachineCodeView(props: MachineCodeVerifyCardProps): MachineCodeViewModel {
  const parsed = props.parse ?? {
    instanceId: props.instanceId,
    fingerprintHash: props.fingerprintHash,
    platform: props.platform,
  }
  const mismatched =
    Boolean(props.selectedInstanceId) && Boolean(parsed.instanceId) && props.selectedInstanceId !== parsed.instanceId
  const verdict = props.parseError
    ? 'format_error'
    : (props.verdict ?? (mismatched ? 'instance_mismatch' : props.valid === false ? 'format_error' : 'valid'))

  if (verdict === 'valid') {
    return {
      verdict,
      parsed,
      alertType: 'success',
      title: '机器码有效',
      description: '实例标识与指纹摘要已通过核验',
    }
  }

  if (verdict === 'instance_mismatch') {
    return {
      verdict,
      parsed,
      alertType: 'error',
      title: '实例不匹配',
      description: '机器码中的实例标识与当前选择实例不一致',
    }
  }

  if (verdict === 'stale') {
    return {
      verdict,
      parsed,
      alertType: 'warning',
      title: '机器码已过期',
      description: '请客户重新生成机器码后再签发',
    }
  }

  return {
    verdict,
    parsed,
    alertType: 'error',
    title: '格式错误',
    description: props.parseError ?? '机器码内容无法解析',
  }
}

/** 将机器码分因子摘要转成可读且不泄露明文的展示文本。 */
function formatFactorHashes(factorHashes?: Record<string, string>): string {
  if (!factorHashes || Object.keys(factorHashes).length === 0) {
    return '-'
  }
  return Object.entries(factorHashes)
    .map(([key, value]) => `${key}:${formatFingerprintDigest(value, 8)}`)
    .join(' / ')
}

/** 渲染机器码核验卡，供在线签发和离线签发复用。 */
export function MachineCodeVerifyCard(props: MachineCodeVerifyCardProps) {
  const view = resolveMachineCodeView(props)
  const Icon = view.verdict === 'valid' ? ShieldCheck : FileWarning

  return (
    <section className="professional-panel" data-verdict={view.verdict}>
      <div className="professional-panel__title">
        <Cpu size={18} />
        <span>{props.fileName ?? 'machine-code.json'}</span>
      </div>
      <Alert
        description={view.description}
        icon={<Icon size={16} />}
        message={view.title}
        showIcon
        type={view.alertType}
      />
      <Descriptions
        className="professional-descriptions"
        column={1}
        items={[
          { key: 'instance', label: '实例标识', children: view.parsed.instanceId ?? '-' },
          {
            key: 'fingerprint',
            label: '指纹摘要',
            children: (
              <span className="professional-mono">{formatFingerprintDigest(view.parsed.fingerprintHash, 16)}</span>
            ),
          },
          {
            key: 'factorHashes',
            label: '因子摘要',
            children: <span className="professional-mono">{formatFactorHashes(view.parsed.factorHashes)}</span>,
          },
          { key: 'factorCount', label: '因子数量', children: view.parsed.factorCount ?? '-' },
          { key: 'schema', label: '指纹 schema', children: view.parsed.fingerprintSchemaVersion ?? '-' },
          { key: 'platform', label: '平台', children: view.parsed.platform ?? '-' },
          {
            key: 'privacy',
            label: '隐私检测',
            children: view.parsed.privacyCheck === 'failed' ? '发现疑似硬件明文' : '仅包含摘要',
          },
          { key: 'generatedAt', label: '生成时间', children: formatDateTime(view.parsed.generatedAt) },
        ]}
        size="small"
      />
    </section>
  )
}
