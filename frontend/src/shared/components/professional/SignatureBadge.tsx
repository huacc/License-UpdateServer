import './professional.css'

import { CircleAlert, ShieldCheck, ShieldOff } from 'lucide-react'

import type { SignatureState } from '@/shared/types/enums'

/** 签名状态标记入参，对齐 UI 设计文档 5.3。 */
export interface SignatureBadgeProps {
  state?: SignatureState
  signed?: boolean
  algorithm?: string
  signedAt?: string
  signedBy?: string
}

/** 签名状态展示配置。 */
const signatureConfig: Record<SignatureState, { label: string; tone: 'success' | 'warning' | 'danger' }> = {
  signed: { label: '已签名', tone: 'success' },
  unsigned: { label: '未签名', tone: 'warning' },
  missing: { label: '签名缺失', tone: 'danger' },
}

/** 根据兼容入参计算签名状态。 */
function resolveSignatureState(props: SignatureBadgeProps): SignatureState {
  if (props.state) {
    return props.state
  }
  return props.signed ? 'signed' : 'unsigned'
}

/** 渲染签名状态标记，默认算法为 Ed25519。 */
export function SignatureBadge(props: SignatureBadgeProps) {
  const state = resolveSignatureState(props)
  const config = signatureConfig[state]
  const Icon = state === 'signed' ? ShieldCheck : state === 'missing' ? ShieldOff : CircleAlert

  return (
    <span className={`signature-badge signature-badge--${config.tone}`} data-state={state}>
      <Icon size={15} />
      <span>{config.label}</span>
      <span className="signature-badge__algorithm">{props.algorithm ?? 'Ed25519'}</span>
      {props.signedAt && <span className="signature-badge__meta">{props.signedAt}</span>}
      {props.signedBy && <span className="signature-badge__meta">{props.signedBy}</span>}
    </span>
  )
}
