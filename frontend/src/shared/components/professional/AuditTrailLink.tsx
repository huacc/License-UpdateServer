import './professional.css'

import { ClipboardList } from 'lucide-react'
import { Link } from 'react-router-dom'

/** 审计追溯链接入参，支持 requestId、auditId 与对象维度定位。 */
export interface AuditTrailLinkProps {
  requestId?: string
  auditId?: string
  label?: string
  objectType?: string
  objectId?: string
  direction?: 'page' | 'drawer'
}

/** 根据审计定位字段生成稳定查询参数。 */
function buildAuditSearch(props: AuditTrailLinkProps): string {
  const params = new URLSearchParams()
  if (props.requestId) {
    params.set('requestId', props.requestId)
  }
  if (props.auditId) {
    params.set('auditId', props.auditId)
  }
  if (props.objectType) {
    params.set('objectType', props.objectType)
  }
  if (props.objectId) {
    params.set('objectId', props.objectId)
  }
  if (props.direction) {
    params.set('direction', props.direction)
  }
  return params.toString()
}

/** 渲染审计追溯链接，所有授权、吊销、发布动作都可携带 requestId 或 auditId。 */
export function AuditTrailLink(props: AuditTrailLinkProps) {
  const search = buildAuditSearch(props)
  const disabled = !search

  if (disabled) {
    return <span className="audit-trail-link audit-trail-link--disabled">{props.label ?? '查看审计'}</span>
  }

  return (
    <Link className="audit-trail-link" to={`/audits?${search}`}>
      <ClipboardList size={15} />
      <span>{props.label ?? '查看审计'}</span>
    </Link>
  )
}
