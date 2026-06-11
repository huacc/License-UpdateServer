import './professional.css'

import { Alert, Descriptions, Tag } from 'antd'
import { FileCheck2 } from 'lucide-react'

import type { ReleaseChannel } from '@/shared/types/enums'
import type { DbMigrationInfo, ManifestCheckState, VersionCompatRange } from '@/shared/types/version'

import { SignatureBadge } from './SignatureBadge'

/** manifest 校验状态。 */
export type ManifestVerifyState = 'verifying' | 'passed' | 'failed'

/** Manifest 面板入参，对齐 UI 设计文档 5.4。 */
export interface ManifestPanelProps {
  version?: string
  channel?: ReleaseChannel
  sizeBytes?: number
  fileSize?: number
  sha256?: string
  checksum?: string
  compatRange?: VersionCompatRange | string
  requiresEntitlement?: boolean
  dbMigration?: DbMigrationInfo | { from: number; to: number; reversible: boolean }
  signature?: string
  checks?: ManifestCheckState
  manifestSigned?: boolean
  verifyState?: ManifestVerifyState
  failReason?: string
  releaseSequence?: number
  release_sequence?: number
}

/** 将字节数格式化为稳定宽度的升级包大小文案。 */
function formatBytes(sizeBytes?: number): string {
  if (typeof sizeBytes !== 'number') {
    return '-'
  }
  if (sizeBytes < 1024 * 1024) {
    return `${(sizeBytes / 1024).toFixed(1)} KB`
  }
  return `${(sizeBytes / 1024 / 1024).toFixed(1)} MB`
}

/** 截断 checksum，避免列表和面板被长摘要撑开。 */
function formatChecksum(value?: string): string {
  if (!value) {
    return '-'
  }
  return `${value.slice(0, 16)}...${value.slice(-8)}`
}

/** 归一化数据库迁移字段，兼容 UI 文档的 from/to 和 P11 DTO 的 fromSchema/toSchema。 */
function normalizeDbMigration(dbMigration?: ManifestPanelProps['dbMigration']): DbMigrationInfo | undefined {
  if (!dbMigration) {
    return undefined
  }
  if ('present' in dbMigration) {
    return dbMigration
  }
  return {
    present: true,
    fromSchema: dbMigration.from,
    toSchema: dbMigration.to,
    reversible: dbMigration.reversible,
    scriptCount: 1,
  }
}

/** 渲染 manifest 校验面板，展示签名、checksum、发布序号和数据库迁移检测结果。 */
export function ManifestPanel({
  version,
  channel,
  sizeBytes,
  fileSize,
  sha256,
  checksum,
  compatRange,
  requiresEntitlement,
  dbMigration,
  signature,
  checks,
  manifestSigned,
  verifyState,
  failReason,
  releaseSequence,
  release_sequence,
}: ManifestPanelProps) {
  const normalizedMigration = normalizeDbMigration(dbMigration)
  const actualSize = sizeBytes ?? fileSize
  const actualChecksum = sha256 ?? checksum
  const actualReleaseSequence = releaseSequence ?? release_sequence
  const compatText =
    typeof compatRange === 'string' ? compatRange : `${compatRange?.min ?? '-'} - ${compatRange?.max ?? '-'}`
  const signatureState = manifestSigned === false ? 'missing' : signature || checks?.signature ? 'signed' : 'unsigned'
  const failed = verifyState === 'failed' || Object.values(checks ?? {}).some((item) => !item)

  return (
    <section className="manifest-panel">
      <div className="manifest-panel__heading">
        <FileCheck2 size={18} />
        <strong>Manifest</strong>
        {version && <Tag>{version}</Tag>}
        {channel && <Tag color="blue">{channel}</Tag>}
      </div>
      {failed && <Alert message={failReason ?? 'manifest 校验未全部通过'} showIcon type="error" />}
      <Descriptions
        className="professional-descriptions"
        column={1}
        items={[
          { key: 'signature', label: '签名', children: <SignatureBadge algorithm="Ed25519" state={signatureState} /> },
          {
            key: 'checksum',
            label: 'SHA-256',
            children: <span className="professional-mono">{formatChecksum(actualChecksum)}</span>,
          },
          { key: 'releaseSequence', label: '发布序号', children: actualReleaseSequence ?? '-' },
          { key: 'size', label: '升级包大小', children: formatBytes(actualSize) },
          { key: 'compat', label: '兼容范围', children: compatText },
          { key: 'entitlement', label: '授权要求', children: requiresEntitlement ? '需要授权' : '无额外授权' },
          {
            key: 'migration',
            label: '数据库迁移',
            children: normalizedMigration?.present
              ? `包含 ${normalizedMigration.scriptCount} 个脚本，${normalizedMigration.fromSchema ?? '-'} -> ${
                  normalizedMigration.toSchema ?? '-'
                }，${normalizedMigration.reversible ? '可回滚' : '不可回滚'}`
              : '未检测到',
          },
        ]}
        size="small"
      />
    </section>
  )
}
