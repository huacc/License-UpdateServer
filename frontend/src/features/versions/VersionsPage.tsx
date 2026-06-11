import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Select, Space, Table, Tabs, Tag, Typography, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Archive, FileCheck2, RefreshCw } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'

import { productsApi, versionsApi } from '@/shared/api'
import { DangerConfirmDialog, ManifestPanel } from '@/shared/components/professional'
import { StatusBadge, type VersionBadgeState } from '@/shared/components/StatusBadge/StatusBadge'
import type { VersionRecord, VersionState } from '@/shared/types'
import { logInfo } from '@/shared/utils/logger'
import { VersionPublishPage } from './VersionPublishPage'
import './versions.css'

type VersionTabKey = 'all' | VersionState

interface UnpublishTarget {
  version: VersionRecord
  reason?: string
}

const versionTabs: Array<{ key: VersionTabKey; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'draft', label: '草稿' },
  { key: 'processing', label: '签名中' },
  { key: 'ready', label: '待发布' },
  { key: 'published', label: '已发布' },
  { key: 'archived', label: '已下架' },
]

/** 将版本状态映射到既有 StatusBadge 样式。 */
function toVersionBadgeState(state: VersionState): VersionBadgeState {
  if (state === 'archived') {
    return 'archived'
  }
  if (state === 'ready' || state === 'processing') {
    return 'ready'
  }
  return state === 'published' ? 'published' : 'draft'
}

/** 计算版本状态摘要，用于状态 Tab。 */
function buildVersionSummary(rows: VersionRecord[]) {
  return rows.reduce(
    (summary, item) => {
      summary.all += 1
      summary[item.state] += 1
      return summary
    },
    { all: 0, draft: 0, processing: 0, ready: 0, published: 0, archived: 0 },
  )
}

/** 版本发布列表与下架护栏页面，追溯 UI §4.6 与执行计划 P13.3。 */
export function VersionsPage() {
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const creating = location.pathname.includes('/versions/create')
  const queryClient = useQueryClient()
  const [messageApi, messageContextHolder] = message.useMessage()
  const [activeTab, setActiveTab] = useState<VersionTabKey>('all')
  const [productId, setProductId] = useState<string | undefined>(searchParams.get('productId') ?? undefined)
  const [unpublishTarget, setUnpublishTarget] = useState<UnpublishTarget | null>(null)

  const versionsQuery = useQuery({
    queryKey: ['p13-versions', productId],
    queryFn: () => versionsApi.list({ productId, pageSize: 200 }),
  })
  const productsQuery = useQuery({
    queryKey: ['p13-versions', 'products'],
    queryFn: () => productsApi.list({ pageSize: 100 }),
  })

  const versions = useMemo(() => versionsQuery.data?.items ?? [], [versionsQuery.data?.items])
  const summary = useMemo(() => buildVersionSummary(versions), [versions])
  const visibleVersions = useMemo(
    () => versions.filter((item) => activeTab === 'all' || item.state === activeTab),
    [activeTab, versions],
  )

  const unpublishMutation = useMutation({
    mutationFn: (target: UnpublishTarget) => versionsApi.unpublish(target.version.versionId),
    onSuccess: async () => {
      logInfo('version_unpublish_success', { intent: '完成版本下架并刷新版本列表' })
      messageApi.success('版本已下架')
      setUnpublishTarget(null)
      await queryClient.invalidateQueries({ queryKey: ['p13-versions'] })
    },
  })

  const columns: ColumnsType<VersionRecord> = [
    {
      title: '版本号',
      dataIndex: 'version',
      width: 120,
      render: (value: string) => <span className="identifier-text">{value}</span>,
    },
    {
      title: '产品',
      dataIndex: 'productName',
      width: 120,
      render: (value: string, row) => <Tag color="blue">{value || row.productId}</Tag>,
    },
    {
      title: '发布日期',
      dataIndex: 'releaseDate',
      width: 130,
      render: (value: string) => (value ? value.slice(0, 10) : '-'),
    },
    {
      title: '兼容范围',
      dataIndex: 'compatRange',
      width: 180,
      render: (_, row) => `${row.compatRange.min} - ${row.compatRange.max}`,
    },
    {
      title: '升级包',
      dataIndex: 'package',
      width: 260,
      render: (_, row) =>
        row.package ? (
          <div className="version-package-cell">
            <ManifestPanel
              version={row.version}
              channel={row.channel}
              checksum={row.package.sha256}
              dbMigration={row.package.dbMigration}
              fileSize={row.package.sizeBytes}
              manifestSigned
              releaseSequence={row.releaseSequence}
              requiresEntitlement={row.requiresEntitlement}
              compatRange={row.compatRange}
            />
          </div>
        ) : (
          <StatusBadge state="pending" text="待上传" />
        ),
    },
    {
      title: '状态',
      dataIndex: 'state',
      width: 110,
      render: (value: VersionState) => <StatusBadge state={toVersionBadgeState(value)} />,
    },
    {
      title: '发布序号',
      dataIndex: 'releaseSequence',
      width: 110,
      render: (value: number) => <Typography.Text code>{value}</Typography.Text>,
    },
    {
      title: '回滚许可',
      dataIndex: 'rollbackAllowed',
      width: 110,
      render: (value: boolean) => (value ? <Tag color="orange">允许</Tag> : <Tag>禁止</Tag>),
    },
    {
      title: '操作',
      key: 'action',
      width: 180,
      render: (_, row) => (
        <Space size={4}>
          <Button icon={<FileCheck2 size={14} />} size="small" type="link">
            <Link to={`/versions/create?from=${row.versionId}`}>详情</Link>
          </Button>
          <Button
            danger
            disabled={row.state !== 'published'}
            icon={<Archive size={14} />}
            size="small"
            type="link"
            onClick={() => setUnpublishTarget({ version: row })}
          >
            下架
          </Button>
        </Space>
      ),
    },
  ]

  if (creating) {
    return <VersionPublishPage />
  }

  return (
    <section className="ops-panel versions-page">
      {messageContextHolder}
      <div className="ops-panel-header">
        <strong>版本列表</strong>
        <Space>
          <Button icon={<RefreshCw size={16} />} size="small" onClick={() => void versionsQuery.refetch()} />
          <Button type="primary">
            <Link to="/versions/create">创建版本</Link>
          </Button>
        </Space>
      </div>
      <div className="ops-panel-body">
        <div className="version-filter-row">
          <Select
            allowClear
            aria-label="版本产品筛选"
            loading={productsQuery.isLoading}
            options={(productsQuery.data?.items ?? []).map((item) => ({
              label: `${item.name} / ${item.code}`,
              value: item.id,
            }))}
            placeholder="产品"
            value={productId}
            onChange={setProductId}
          />
        </div>
        <Tabs
          activeKey={activeTab}
          items={versionTabs.map((item) => ({ key: item.key, label: `${item.label} ${summary[item.key]}` }))}
          onChange={(key) => setActiveTab(key as VersionTabKey)}
        />
        <Table<VersionRecord>
          columns={columns}
          dataSource={visibleVersions}
          loading={versionsQuery.isLoading}
          pagination={{ pageSize: 20, showSizeChanger: false }}
          rowKey="versionId"
          scroll={{ x: 1280 }}
          size="middle"
        />
      </div>
      <DangerConfirmDialog
        action="unpublish_version"
        confirmKeyword={unpublishTarget?.version.version ?? ''}
        impactText="下架后，该版本不再出现在客户端检查更新结果中；历史 manifest 与审计记录仍保留。"
        onCancel={() => setUnpublishTarget(null)}
        onConfirm={() =>
          unpublishTarget ? unpublishMutation.mutateAsync(unpublishTarget).then(() => undefined) : undefined
        }
        open={Boolean(unpublishTarget)}
        targetLabel={unpublishTarget ? `下架版本 ${unpublishTarget.version.version}` : undefined}
        title="下架版本"
      />
    </section>
  )
}
