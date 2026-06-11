import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Descriptions, Drawer, Empty, Form, Input, Select, Space, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Download, RotateCcw, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { auditsApi, customersApi, instancesApi } from '@/shared/api'
import { MaskedSecret } from '@/shared/components/professional'
import { StatusBadge } from '@/shared/components/StatusBadge/StatusBadge'
import { auditActions, type AuditAction, type AuditEntry, type AuditObjectType } from '@/shared/types'
import { t } from '@/shared/i18n'
import { logInfo } from '@/shared/utils/logger'
import { formatDateTime } from '@/shared/utils/time'
import './audits.css'

interface AuditFilters {
  keyword: string
  action?: AuditAction
  customerId?: string
  instanceId?: string
  result?: AuditEntry['result']
  timeFrom: string
  timeTo: string
}

const actionText: Record<AuditAction, string> = {
  'auth.login': '管理员登录',
  'auth.logout': '管理员登出',
  'customer.create': '创建客户',
  'customer.update': '更新客户',
  'customer.disable': '停用客户',
  'instance.create': '创建实例',
  'instance.update': '更新实例',
  'instance.disable': '停用实例',
  'license.issue': '签发 License',
  'license.offline_issue': '离线签发 License',
  'license.renew': '续期 License',
  'license.revoke': '吊销 License',
  'license.activate': '在线激活',
  'license.lease': '在线续租',
  'license.token_rotate': '凭据轮换',
  'license.token_reset': '凭据重置',
  'version.create': '创建版本',
  'version.publish': '发布版本',
  'version.unpublish': '下架版本',
  'version.archive': '归档版本',
  'update.download_grant': '下载授权',
  'update.download': '下载升级包',
  'api.auth_failed': 'API 鉴权失败',
}

/** 从追溯链接查询参数生成审计筛选初值。 */
function buildInitialFilters(searchParams: URLSearchParams): AuditFilters {
  return {
    keyword: searchParams.get('keyword') ?? '',
    action: (searchParams.get('action') as AuditAction | null) ?? undefined,
    customerId: searchParams.get('customerId') ?? undefined,
    instanceId: searchParams.get('instanceId') ?? undefined,
    result: (searchParams.get('result') as AuditEntry['result'] | null) ?? undefined,
    timeFrom: searchParams.get('timeFrom') ?? '',
    timeTo: searchParams.get('timeTo') ?? '',
  }
}

/** 从 URL 中读取对象追溯参数，确保 License/实例/版本页可跳入审计页自动过滤。 */
function buildTraceFilters(searchParams: URLSearchParams) {
  return {
    auditId: searchParams.get('auditId') ?? undefined,
    requestId: searchParams.get('requestId') ?? undefined,
    objectType: (searchParams.get('objectType') as AuditObjectType | null) ?? undefined,
    objectId: searchParams.get('objectId') ?? undefined,
  }
}

/** 将参数摘要中的 sha256 摘要拆出，并用 MaskedSecret 避免明文凭据或完整哈希进入 DOM。 */
function renderParamsDigest(value?: string) {
  if (!value) {
    return '-'
  }
  const match = value.match(/sha256:[a-z0-9]+/i)
  if (!match || match.index === undefined) {
    return <span>{value}</span>
  }
  const prefix = value.slice(0, match.index)
  const suffix = value.slice(match.index + match[0].length)
  return (
    <span className="audit-params-digest">
      <span>{prefix}</span>
      <MaskedSecret value={match[0]} visibleSuffix={8} copyable={false} />
      <span>{suffix}</span>
    </span>
  )
}

/** 导出前再次脱敏敏感摘要，避免 CSV 泄露凭据或完整哈希。 */
function sanitizeDigestForExport(value?: string): string {
  return value?.replace(/sha256:[a-z0-9]+/gi, 'sha256:********') ?? ''
}

/** 审计日志页，追溯 UI §4.7 的只读、多维筛选、脱敏和操作追溯链要求。 */
export function AuditsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [filters, setFilters] = useState<AuditFilters>(() => buildInitialFilters(searchParams))
  const [draftFilters, setDraftFilters] = useState<AuditFilters>(() => buildInitialFilters(searchParams))
  const [selectedAudit, setSelectedAudit] = useState<AuditEntry | null>(null)
  const traceFilters = useMemo(() => buildTraceFilters(searchParams), [searchParams])

  const auditsQuery = useQuery({
    queryKey: ['p14-audits', filters, traceFilters],
    queryFn: () =>
      auditsApi.list({
        ...filters,
        ...traceFilters,
        keyword: filters.keyword || undefined,
        timeFrom: filters.timeFrom || undefined,
        timeTo: filters.timeTo || undefined,
        pageSize: 50,
      }),
  })

  const customersQuery = useQuery({
    queryKey: ['p14-audit-customers'],
    queryFn: () => customersApi.list({ pageSize: 200 }),
  })

  const instancesQuery = useQuery({
    queryKey: ['p14-audit-instances'],
    queryFn: () => instancesApi.list({ pageSize: 200 }),
  })

  const auditRows = auditsQuery.data?.items ?? []

  /** 提交筛选条件，并将可分享筛选写回 URL。 */
  const handleSearch = () => {
    logInfo('audit_page_search', { intent: '按多维条件检索审计日志', action: draftFilters.action })
    setFilters(draftFilters)
    const params = new URLSearchParams()
    Object.entries(draftFilters).forEach(([key, value]) => {
      if (value) {
        params.set(key, value)
      }
    })
    setSearchParams(params)
  }

  /** 重置筛选，清理追溯参数与表单状态。 */
  const handleReset = () => {
    logInfo('audit_page_reset', { intent: '重置审计日志筛选条件' })
    const nextFilters: AuditFilters = { keyword: '', timeFrom: '', timeTo: '' }
    setDraftFilters(nextFilters)
    setFilters(nextFilters)
    setSearchParams({})
  }

  /** 导出当前筛选结果，导出内容只包含脱敏摘要。 */
  const handleExport = () => {
    logInfo('audit_page_export_csv', { intent: '导出当前筛选审计日志 CSV，导出摘要保持脱敏' })
    const header = ['时间', '操作类型', '操作者', '客户', '实例', '结果', '参数摘要']
    const rows = auditRows.map((item) => [
      item.occurredAt,
      item.action,
      item.operator,
      item.customerName ?? item.customerId ?? '',
      item.instanceName ?? item.instanceId ?? '',
      item.result,
      sanitizeDigestForExport(item.paramsDigest),
    ])
    const csv = [header, ...rows]
      .map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(','))
      .join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'audit_logs.csv'
    link.click()
    URL.revokeObjectURL(url)
  }

  const columns: ColumnsType<AuditEntry> = [
    {
      title: '时间',
      dataIndex: 'occurredAt',
      width: 170,
      render: (value: string) => <span className="audit-time">{formatDateTime(value)}</span>,
    },
    {
      title: '操作类型',
      dataIndex: 'action',
      width: 170,
      render: (value: AuditAction) => (
        <Tag className="audit-action-tag" color={value.includes('failed') ? 'red' : 'blue'}>
          {actionText[value]}
        </Tag>
      ),
    },
    { title: '操作者', dataIndex: 'operator', width: 120 },
    {
      title: '客户 / 实例',
      key: 'object',
      width: 200,
      render: (_, row) => (
        <div className="audit-object-cell">
          <span>{row.customerName ?? row.customerId ?? '-'}</span>
          <Typography.Text type="secondary">{row.instanceName ?? row.instanceId ?? '-'}</Typography.Text>
        </div>
      ),
    },
    {
      title: '结果',
      dataIndex: 'result',
      width: 110,
      render: (value: AuditEntry['result']) => (
        <StatusBadge state={value === 'success' ? 'verified' : 'failed'} text={value === 'success' ? '成功' : '失败'} />
      ),
    },
    {
      title: '参数摘要',
      dataIndex: 'paramsDigest',
      responsive: ['lg'],
      render: (value?: string) => renderParamsDigest(value),
    },
    {
      title: t('audit.detail'),
      key: 'detail',
      fixed: 'right',
      width: 100,
      render: (_, row) => (
        <Button
          aria-label={`展开审计详情 ${row.id}`}
          size="small"
          type="link"
          onClick={() => {
            logInfo('audit_detail_open', { intent: '打开只读审计详情抽屉', auditId: row.id })
            setSelectedAudit(row)
          }}
        >
          展开
        </Button>
      ),
    },
  ]

  return (
    <section className="audit-page">
      <section className="ops-panel">
        <div className="ops-panel-header">
          <strong>{t('audit.title')}</strong>
          <Button icon={<Download size={16} />} onClick={handleExport} size="small">
            {t('audit.export')}
          </Button>
        </div>
        <div className="ops-panel-body">
          {(traceFilters.auditId || traceFilters.requestId || traceFilters.objectId) && (
            <Alert
              className="audit-trace-alert"
              message="已应用追溯链筛选"
              description={`audit_id=${traceFilters.auditId ?? '-'} request_id=${traceFilters.requestId ?? '-'} object=${traceFilters.objectType ?? '-'}:${traceFilters.objectId ?? '-'}`}
              showIcon
              type="info"
            />
          )}
          <Form className="audit-filter-form" layout="vertical" onFinish={handleSearch}>
            <Form.Item label={t('audit.keyword')}>
              <Input
                aria-label={t('audit.keyword')}
                allowClear
                value={draftFilters.keyword}
                onChange={(event) => setDraftFilters((old) => ({ ...old, keyword: event.target.value }))}
              />
            </Form.Item>
            <Form.Item label={t('audit.action')}>
              <Select
                aria-label={t('audit.action')}
                allowClear
                options={auditActions.map((action) => ({ label: actionText[action], value: action }))}
                value={draftFilters.action}
                onChange={(value) => setDraftFilters((old) => ({ ...old, action: value }))}
              />
            </Form.Item>
            <Form.Item label={t('audit.customer')}>
              <Select
                aria-label={t('audit.customer')}
                allowClear
                loading={customersQuery.isLoading}
                options={(customersQuery.data?.items ?? []).map((customer) => ({
                  label: customer.name,
                  value: customer.id,
                }))}
                value={draftFilters.customerId}
                onChange={(value) => setDraftFilters((old) => ({ ...old, customerId: value }))}
              />
            </Form.Item>
            <Form.Item label={t('audit.instance')}>
              <Select
                aria-label={t('audit.instance')}
                allowClear
                loading={instancesQuery.isLoading}
                options={(instancesQuery.data?.items ?? []).map((instance) => ({
                  label: `${instance.customerName} / ${instance.name}`,
                  value: instance.id,
                }))}
                value={draftFilters.instanceId}
                onChange={(value) => setDraftFilters((old) => ({ ...old, instanceId: value }))}
              />
            </Form.Item>
            <Form.Item label={t('audit.result')}>
              <Select
                aria-label={t('audit.result')}
                allowClear
                options={[
                  { label: '成功', value: 'success' },
                  { label: '失败', value: 'failure' },
                ]}
                value={draftFilters.result}
                onChange={(value) => setDraftFilters((old) => ({ ...old, result: value }))}
              />
            </Form.Item>
            <Form.Item label="开始日期">
              <Input
                aria-label="开始日期"
                type="date"
                value={draftFilters.timeFrom}
                onChange={(event) => setDraftFilters((old) => ({ ...old, timeFrom: event.target.value }))}
              />
            </Form.Item>
            <Form.Item label="结束日期">
              <Input
                aria-label="结束日期"
                type="date"
                value={draftFilters.timeTo}
                onChange={(event) => setDraftFilters((old) => ({ ...old, timeTo: event.target.value }))}
              />
            </Form.Item>
            <Form.Item className="audit-filter-actions" label=" ">
              <Space>
                <Button htmlType="submit" icon={<Search size={16} />} type="primary">
                  {t('audit.search')}
                </Button>
                <Button icon={<RotateCcw size={16} />} onClick={handleReset}>
                  {t('audit.reset')}
                </Button>
              </Space>
            </Form.Item>
          </Form>
        </div>
      </section>

      <section aria-label="审计日志只读列表" className="ops-panel audit-table-panel">
        <div className="ops-panel-body">
          <Table<AuditEntry>
            columns={columns}
            dataSource={auditRows}
            locale={{ emptyText: <Empty description="暂无审计记录" /> }}
            loading={auditsQuery.isLoading}
            pagination={{ pageSize: 20, showSizeChanger: false }}
            rowKey="id"
            scroll={{ x: 1080 }}
            size="middle"
          />
        </div>
      </section>

      <Drawer
        destroyOnHidden
        onClose={() => setSelectedAudit(null)}
        open={Boolean(selectedAudit)}
        title="审计详情"
        width={560}
      >
        {selectedAudit && (
          <div className="audit-detail-drawer">
            <Alert message={t('audit.sensitiveNotice')} showIcon type="warning" />
            <Descriptions
              column={1}
              items={[
                { key: 'requestId', label: 'request_id', children: selectedAudit.requestId },
                { key: 'ip', label: 'IP', children: selectedAudit.ip ?? '-' },
                { key: 'operator', label: '操作者', children: selectedAudit.operator },
                { key: 'action', label: '操作类型', children: actionText[selectedAudit.action] },
                { key: 'result', label: '结果', children: selectedAudit.result === 'success' ? '成功' : '失败' },
                { key: 'duration', label: '耗时', children: `${selectedAudit.durationMs ?? 0}ms` },
                {
                  key: 'customer',
                  label: '客户',
                  children: selectedAudit.customerName ?? selectedAudit.customerId ?? '-',
                },
                {
                  key: 'instance',
                  label: '实例',
                  children: selectedAudit.instanceName ?? selectedAudit.instanceId ?? '-',
                },
                { key: 'license', label: 'license_id', children: selectedAudit.licenseId ?? '-' },
                { key: 'version', label: 'version', children: selectedAudit.version ?? selectedAudit.versionId ?? '-' },
                {
                  key: 'params',
                  label: '关键参数摘要',
                  children: renderParamsDigest(selectedAudit.paramsDigest),
                },
                { key: 'failure', label: '失败原因', children: selectedAudit.failureReason ?? '-' },
              ]}
              size="small"
            />
            <Space wrap>
              {selectedAudit.instanceId && <Link to={`/instances/${selectedAudit.instanceId}`}>查看实例</Link>}
              {selectedAudit.licenseId && <Link to={`/licenses?keyword=${selectedAudit.licenseId}`}>查看 License</Link>}
              {selectedAudit.versionId && <Link to="/versions">查看版本</Link>}
            </Space>
          </div>
        )}
      </Drawer>
    </section>
  )
}
