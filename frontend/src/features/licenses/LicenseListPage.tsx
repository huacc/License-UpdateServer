import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Input, Select, Space, Table, Tabs, Tag, Typography, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { ClipboardList, FilePlus2, RefreshCw, RotateCw, Search, ShieldOff } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { customersApi, licensesApi, productsApi } from '@/shared/api'
import { AuditTrailLink, DangerConfirmDialog, LicenseStatusBadge } from '@/shared/components/professional'
import type { Edition, LicenseRecord, LicenseState } from '@/shared/types'
import { logInfo } from '@/shared/utils/logger'
import './licenses.css'

type LicenseTabKey = 'all' | 'valid' | 'expiring_soon' | 'expired' | 'revoked'

interface RevokeTarget {
  license: LicenseRecord
  reason: string
  note?: string
}

const licenseTabs: Array<{ key: LicenseTabKey; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'valid', label: '有效' },
  { key: 'expiring_soon', label: '即将到期' },
  { key: 'expired', label: '已过期' },
  { key: 'revoked', label: '已吊销' },
]

const editionText: Record<Edition, string> = {
  trial: '试用版',
  standard: '标准版',
  enterprise: '企业版',
}

const revokeReasonOptions = [
  { label: '客户违约', value: 'breach' },
  { label: '重新签发', value: 'reissue' },
  { label: '测试回收', value: 'test_recycle' },
  { label: '其他', value: 'other' },
]

/** 计算 License 状态摘要，用于摘要条和状态 Tab 数量。 */
function buildLicenseSummary(rows: LicenseRecord[]) {
  return rows.reduce(
    (summary, item) => {
      summary.all += 1
      if (item.state in summary) {
        summary[item.state as LicenseTabKey] += 1
      }
      return summary
    },
    { all: 0, valid: 0, expiring_soon: 0, expired: 0, revoked: 0 },
  )
}

/** 判断 License 是否符合当前本地筛选条件。 */
function matchLicenseFilters(
  item: LicenseRecord,
  filters: {
    tab: LicenseTabKey
    keyword: string
    customerId?: string
    productId?: string
    ownerCustomerId?: string
    edition?: Edition
  },
) {
  const matchedTab = filters.tab === 'all' || item.state === filters.tab
  const matchedKeyword =
    !filters.keyword ||
    item.licenseId.includes(filters.keyword) ||
    item.customerName.includes(filters.keyword) ||
    item.instanceName.includes(filters.keyword) ||
    item.productName.includes(filters.keyword) ||
    item.ownerCustomerName?.includes(filters.keyword)
  const matchedCustomer = !filters.customerId || item.customerId === filters.customerId
  const matchedProduct = !filters.productId || item.productId === filters.productId
  const matchedOwner = !filters.ownerCustomerId || item.ownerCustomerId === filters.ownerCustomerId
  const matchedEdition = !filters.edition || item.edition === filters.edition
  return matchedTab && matchedKeyword && matchedCustomer && matchedProduct && matchedOwner && matchedEdition
}

/** License 全量台账与吊销页面，追溯 UI §4.5 与执行计划 P13.2。 */
export function LicenseListPage() {
  const queryClient = useQueryClient()
  const [searchParams] = useSearchParams()
  const [messageApi, messageContextHolder] = message.useMessage()
  const [activeTab, setActiveTab] = useState<LicenseTabKey>('all')
  const [keyword, setKeyword] = useState('')
  const [productId, setProductId] = useState<string | undefined>(searchParams.get('productId') ?? undefined)
  const [customerId, setCustomerId] = useState<string>()
  const [ownerCustomerId, setOwnerCustomerId] = useState<string>()
  const [edition, setEdition] = useState<Edition>()
  const [revokeTarget, setRevokeTarget] = useState<RevokeTarget | null>(null)

  const licensesQuery = useQuery({
    queryKey: ['p13-license-list'],
    queryFn: () => licensesApi.list({ pageSize: 200 }),
  })
  const customersQuery = useQuery({
    queryKey: ['p13-license-list', 'customers'],
    queryFn: () => customersApi.list({ pageSize: 100 }),
  })
  const productsQuery = useQuery({
    queryKey: ['p13-license-list', 'products'],
    queryFn: () => productsApi.list({ pageSize: 100 }),
  })

  const licenses = useMemo(() => licensesQuery.data?.items ?? [], [licensesQuery.data?.items])
  const ownerCustomers = useMemo(
    () =>
      (customersQuery.data?.items ?? []).filter(
        (item) => item.customerType === 'channel' || item.customerType === 'sales',
      ),
    [customersQuery.data?.items],
  )
  const summary = useMemo(() => buildLicenseSummary(licenses), [licenses])
  const visibleLicenses = useMemo(
    () =>
      licenses.filter((item) =>
        matchLicenseFilters(item, { tab: activeTab, keyword, customerId, productId, ownerCustomerId, edition }),
      ),
    [activeTab, customerId, edition, keyword, licenses, ownerCustomerId, productId],
  )

  const revokeMutation = useMutation({
    mutationFn: (target: RevokeTarget) => licensesApi.revoke(target.license.licenseId, { reason: target.reason }),
    onSuccess: async () => {
      logInfo('license_revoke_success', { intent: '完成 License 吊销并刷新台账' })
      messageApi.success('License 已吊销')
      setRevokeTarget(null)
      await queryClient.invalidateQueries({ queryKey: ['p13-license-list'] })
    },
  })

  const columns: ColumnsType<LicenseRecord> = [
    {
      title: 'License ID',
      dataIndex: 'licenseId',
      width: 160,
      render: (value: string, row) => (
        <Link className="identifier-text" to={`/instances/${row.instanceId}`}>
          {value}
        </Link>
      ),
    },
    {
      title: '产品',
      dataIndex: 'productName',
      width: 120,
      render: (value: string, row) => <Tag color="blue">{value || row.productId}</Tag>,
    },
    { title: '客户', dataIndex: 'customerName', width: 140 },
    { title: '归属', dataIndex: 'ownerCustomerName', width: 140, render: (value?: string) => value ?? '直销' },
    { title: '实例', dataIndex: 'instanceName', width: 140 },
    {
      title: '版本',
      dataIndex: 'edition',
      width: 100,
      render: (value: Edition) => <Tag>{editionText[value]}</Tag>,
    },
    {
      title: '到期',
      dataIndex: 'expiresAt',
      width: 160,
      render: (value: string, row) => (
        <div className="license-expiry">
          <strong>{row.daysRemaining > 0 ? `剩 ${row.daysRemaining} 天` : '已过期'}</strong>
          <span>{value.slice(0, 10)}</span>
        </div>
      ),
    },
    {
      title: '状态',
      dataIndex: 'state',
      width: 150,
      render: (value: LicenseState, row) => (
        <LicenseStatusBadge daysRemaining={row.daysRemaining} state={value} size="sm" />
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 260,
      render: (_, row) => (
        <Space size={4}>
          {row.state !== 'revoked' && (
            <Button icon={<RotateCw size={14} />} size="small" type="link">
              <Link to="/licenses/issue">续租</Link>
            </Button>
          )}
          <Button icon={<FilePlus2 size={14} />} size="small" type="link">
            <Link to="/licenses/issue">重新签发</Link>
          </Button>
          <Button
            danger
            disabled={row.state === 'revoked'}
            icon={<ShieldOff size={14} />}
            size="small"
            type="link"
            onClick={() => setRevokeTarget({ license: row, reason: 'reissue' })}
          >
            吊销
          </Button>
          <AuditTrailLink
            objectId={row.licenseId}
            objectType="license"
            requestId={`req_${row.licenseId}`}
            label="审计"
          />
        </Space>
      ),
    },
  ]

  return (
    <section className="ops-panel license-list-page">
      {messageContextHolder}
      <div className="ops-panel-header">
        <strong>License 台账</strong>
        <Space>
          <Button icon={<RefreshCw size={16} />} size="small" onClick={() => void licensesQuery.refetch()} />
          <Button icon={<ClipboardList size={16} />} size="small">
            <Link to="/audits?action=license.revoke">吊销审计</Link>
          </Button>
        </Space>
      </div>
      <div className="ops-panel-body">
        <div className="license-summary-strip">
          <span>有效 {summary.valid}</span>
          <span>即将到期 {summary.expiring_soon}</span>
          <span>已过期 {summary.expired}</span>
          <span>已吊销 {summary.revoked}</span>
        </div>
        <Tabs
          activeKey={activeTab}
          items={licenseTabs.map((item) => ({ key: item.key, label: `${item.label} ${summary[item.key]}` }))}
          onChange={(key) => setActiveTab(key as LicenseTabKey)}
        />
        <div className="license-filter-row">
          <Input
            allowClear
            aria-label="搜索 License ID 或客户"
            prefix={<Search size={16} />}
            placeholder="搜索 License ID / 客户 / 实例"
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
          />
          <Select
            allowClear
            aria-label="产品筛选"
            loading={productsQuery.isLoading}
            options={(productsQuery.data?.items ?? []).map((item) => ({
              label: `${item.name} / ${item.code}`,
              value: item.id,
            }))}
            placeholder="产品"
            value={productId}
            onChange={setProductId}
          />
          <Select
            allowClear
            aria-label="客户筛选"
            loading={customersQuery.isLoading}
            options={(customersQuery.data?.items ?? [])
              .filter((item) => item.customerType === 'end_customer')
              .map((item) => ({ label: item.name, value: item.id }))}
            placeholder="客户"
            value={customerId}
            onChange={setCustomerId}
          />
          <Select
            allowClear
            aria-label="归属筛选"
            loading={customersQuery.isLoading}
            options={ownerCustomers.map((item) => ({ label: item.name, value: item.id }))}
            placeholder="渠道/销售"
            value={ownerCustomerId}
            onChange={setOwnerCustomerId}
          />
          <Select
            allowClear
            aria-label="授权版本筛选"
            options={Object.entries(editionText).map(([value, label]) => ({ label, value }))}
            placeholder="授权版本"
            value={edition}
            onChange={setEdition}
          />
        </div>
        <Table<LicenseRecord>
          columns={columns}
          dataSource={visibleLicenses}
          loading={licensesQuery.isLoading}
          pagination={{ pageSize: 20, showSizeChanger: false }}
          rowKey="licenseId"
          scroll={{ x: 1120 }}
          size="middle"
        />
      </div>
      <DangerConfirmDialog
        action="revoke_license"
        confirmKeyword={revokeTarget?.license.instanceName ?? ''}
        impactText="吊销后，该实例在下一次在线续租时将进入受限模式；操作会写入审计且不可恢复。"
        onCancel={() => setRevokeTarget(null)}
        onConfirm={() => (revokeTarget ? revokeMutation.mutateAsync(revokeTarget).then(() => undefined) : undefined)}
        open={Boolean(revokeTarget)}
        targetLabel={revokeTarget ? `吊销 License ${revokeTarget.license.licenseId}` : undefined}
        title="吊销 License"
      >
        <div className="danger-extra-form">
          <label htmlFor="license-revoke-reason">吊销原因</label>
          <Select
            id="license-revoke-reason"
            options={revokeReasonOptions}
            value={revokeTarget?.reason}
            onChange={(value) => revokeTarget && setRevokeTarget({ ...revokeTarget, reason: value })}
          />
          <label htmlFor="license-revoke-note">备注</label>
          <Input.TextArea
            id="license-revoke-note"
            rows={2}
            value={revokeTarget?.note}
            onChange={(event) => revokeTarget && setRevokeTarget({ ...revokeTarget, note: event.target.value })}
          />
          <Typography.Text type="secondary">
            请输入实例名「{revokeTarget?.license.instanceName ?? '-'}」以确认
          </Typography.Text>
        </div>
      </DangerConfirmDialog>
    </section>
  )
}
