import { useQuery } from '@tanstack/react-query'
import { Alert, Button, List, Skeleton, Statistic, Tag } from 'antd'
import { ArrowRight, FileKey2, HeartPulse, PackageOpen, RefreshCw, Server, Users } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import { auditsApi, healthApi, instancesApi, licensesApi, versionsApi } from '@/shared/api'
import { LicenseStatusBadge } from '@/shared/components/professional'
import type { AuditEntry, InstanceRecord, LicenseRecord, VersionRecord } from '@/shared/types'
import { formatDateTime, isHeartbeatStale } from '@/shared/utils/time'
import './overview.css'

/** 审计动作中文文案映射。 */
const auditActionText: Record<AuditEntry['action'], string> = {
  'auth.login': '管理员登录',
  'auth.logout': '管理员登出',
  'customer.create': '创建客户',
  'customer.update': '更新客户',
  'customer.disable': '停用客户',
  'instance.create': '创建实例',
  'instance.update': '更新实例',
  'instance.disable': '停用实例',
  'license.token_rotate': '凭据轮换',
  'license.token_reset': '凭据重置',
  'license.issue': '签发 License',
  'license.offline_issue': '离线签发 License',
  'license.renew': '续期 License',
  'license.revoke': '吊销 License',
  'license.activate': '在线激活',
  'license.lease': '在线续租',
  'version.create': '创建版本',
  'version.publish': '发布版本',
  'version.unpublish': '下架版本',
  'version.archive': '归档版本',
  'update.download_grant': '授权下载',
  'update.download': '下载升级包',
  'api.auth_failed': 'API 鉴权失败',
}

/** 计算续租异常天数，当前阶段用最近心跳作为可追溯近似依据。 */
function daysSinceHeartbeat(instance: InstanceRecord): number {
  if (!instance.lastHeartbeatAt) {
    return 999
  }
  const diffMs = new Date('2026-06-11T02:30:00Z').getTime() - new Date(instance.lastHeartbeatAt).getTime()
  return Math.max(0, Math.floor(diffMs / (24 * 60 * 60 * 1000)))
}

/** 判断版本是否仍需发布处理。 */
function isPendingRelease(version: VersionRecord): boolean {
  return version.state === 'draft' || version.state === 'processing' || version.state === 'ready'
}

/** 运营总览页，追溯 UI 设计文档 4.1 的指标、待办、健康与近期审计。 */
export function OverviewPage() {
  const licensesQuery = useQuery({
    queryKey: ['overview', 'licenses'],
    queryFn: () => licensesApi.list({ pageSize: 100 }),
  })
  const instancesQuery = useQuery({
    queryKey: ['overview', 'instances'],
    queryFn: () => instancesApi.list({ pageSize: 100 }),
  })
  const versionsQuery = useQuery({
    queryKey: ['overview', 'versions'],
    queryFn: () => versionsApi.list({ pageSize: 100 }),
  })
  const auditsQuery = useQuery({ queryKey: ['overview', 'audits'], queryFn: () => auditsApi.list({ pageSize: 5 }) })
  const healthQuery = useQuery({ queryKey: ['overview', 'health'], queryFn: () => healthApi.get() })

  const licenses = licensesQuery.data?.items ?? []
  const instances = instancesQuery.data?.items ?? []
  const versions = versionsQuery.data?.items ?? []
  const audits = auditsQuery.data?.items ?? []
  const loading = [licensesQuery, instancesQuery, versionsQuery, auditsQuery, healthQuery].some(
    (query) => query.isLoading,
  )

  const expiringLicenses = licenses.filter((item) => item.state === 'expiring_soon')
  const leaseAbnormalInstances = instances.filter(
    (item) =>
      isHeartbeatStale(item.lastHeartbeatAt) ||
      item.credential.status === 'grace' ||
      item.credential.status === 'revoked',
  )
  const pendingVersions = versions.filter(isPendingRelease)
  const metrics = [
    {
      label: '有效 License',
      value: licenses.filter((item) => item.state === 'valid').length,
      icon: <FileKey2 size={18} />,
    },
    { label: '即将到期', value: expiringLicenses.length, icon: <RefreshCw size={18} /> },
    {
      label: '已吊销',
      value: licenses.filter((item) => item.state === 'revoked').length,
      icon: <FileKey2 size={18} />,
    },
    {
      label: '活跃实例',
      value: instances.filter((item) => item.status === 'active').length,
      icon: <Users size={18} />,
    },
    { label: '待发布版本', value: pendingVersions.length, icon: <PackageOpen size={18} /> },
  ]

  if (loading) {
    return <Skeleton active paragraph={{ rows: 10 }} />
  }

  return (
    <div className="ops-grid overview-page">
      {metrics.map((metric) => (
        <section className="ops-panel overview-metric" key={metric.label} aria-label={metric.label}>
          <div className="overview-metric__icon">{metric.icon}</div>
          <div>
            <div className="overview-metric__label">{metric.label}</div>
            <Statistic value={metric.value} />
          </div>
        </section>
      ))}

      <section className="ops-panel ops-span-7">
        <div className="ops-panel-header">
          <strong>待处理事项</strong>
          <Button icon={<ArrowRight size={16} />} size="small" type="text">
            <Link to="/audits">查看审计</Link>
          </Button>
        </div>
        <div className="ops-panel-body overview-todos">
          <TodoBlock title="即将到期 License" count={expiringLicenses.length} link="/licenses?state=expiring_soon">
            <List<LicenseRecord>
              dataSource={expiringLicenses}
              locale={{ emptyText: '暂无即将到期 License' }}
              renderItem={(item) => (
                <List.Item actions={[<Link to={`/instances/${item.instanceId}`}>实例详情</Link>]}>
                  <List.Item.Meta
                    title={`${item.customerName} / ${item.instanceName}`}
                    description={`剩余 ${item.daysRemaining} 天，到期 ${formatDateTime(item.expiresAt)}`}
                  />
                  <LicenseStatusBadge daysRemaining={item.daysRemaining} state={item.state} />
                </List.Item>
              )}
            />
          </TodoBlock>

          <TodoBlock title="续租异常" count={leaseAbnormalInstances.length} link="/customers">
            <List<InstanceRecord>
              dataSource={leaseAbnormalInstances}
              locale={{ emptyText: '暂无续租异常' }}
              renderItem={(item) => (
                <List.Item actions={[<Link to={`/instances/${item.id}`}>处理</Link>]}>
                  <List.Item.Meta
                    title={`${item.customerName} / ${item.name}`}
                    description={`最近心跳 ${formatDateTime(item.lastHeartbeatAt)}，距今 ${daysSinceHeartbeat(item)} 天`}
                  />
                  <Tag color={item.credential.status === 'revoked' ? 'red' : 'orange'}>{item.credential.status}</Tag>
                </List.Item>
              )}
            />
          </TodoBlock>

          <TodoBlock title="待发布版本" count={pendingVersions.length} link="/versions">
            <List<VersionRecord>
              dataSource={pendingVersions}
              locale={{ emptyText: '暂无待发布版本' }}
              renderItem={(item) => (
                <List.Item actions={[<Link to="/versions">进入发布</Link>]}>
                  <List.Item.Meta
                    title={`${item.version} / ${item.channel}`}
                    description={item.package ? '升级包已上传，等待发布' : '草稿版本，等待上传升级包'}
                  />
                  <Tag color={item.package ? 'blue' : 'default'}>{item.package ? '已上传' : '待上传'}</Tag>
                </List.Item>
              )}
            />
          </TodoBlock>
        </div>
      </section>

      <section className="ops-panel ops-span-5">
        <div className="ops-panel-header">
          <strong>服务健康</strong>
          <Button icon={<RefreshCw size={16} />} size="small" type="text" />
        </div>
        <div className="ops-panel-body">
          <Alert
            message={healthQuery.data?.status === 'ok' ? '服务正常' : '服务存在异常'}
            description={`可信服务时间 ${formatDateTime(healthQuery.data?.serverTime)}`}
            showIcon
            type={healthQuery.data?.status === 'ok' ? 'success' : 'warning'}
          />
          <List
            className="overview-health-list"
            dataSource={healthQuery.data?.checks ?? []}
            renderItem={(item) => (
              <List.Item>
                <List.Item.Meta avatar={<Server size={18} />} description={item.detail} title={item.name} />
                <Tag color={item.status === 'ok' ? 'green' : item.status === 'warn' ? 'orange' : 'red'}>
                  {item.status}
                </Tag>
              </List.Item>
            )}
          />
          <Button icon={<HeartPulse size={16} />} type="link">
            <Link to="/health">查看健康详情</Link>
          </Button>
        </div>
      </section>

      <section className="ops-panel ops-span-7">
        <div className="ops-panel-header">
          <strong>最近审计</strong>
          <Button icon={<ArrowRight size={16} />} size="small" type="text">
            <Link to="/audits">查看全部</Link>
          </Button>
        </div>
        <div className="ops-panel-body">
          <List
            dataSource={audits}
            renderItem={(item) => (
              <List.Item>
                <List.Item.Meta
                  description={`${item.operator} / ${item.result === 'success' ? '成功' : '失败'} / ${item.requestId}`}
                  title={`${formatDateTime(item.occurredAt)} ${auditActionText[item.action]}`}
                />
              </List.Item>
            )}
          />
        </div>
      </section>

      <section className="ops-panel ops-span-5">
        <div className="ops-panel-header">
          <strong>快捷操作</strong>
        </div>
        <div className="ops-panel-body overview-actions">
          <Button icon={<FileKey2 size={16} />} type="primary">
            <Link to="/licenses/issue">签发 License</Link>
          </Button>
          <Button icon={<Users size={16} />}>
            <Link to="/customers?action=create">创建客户</Link>
          </Button>
          <Button icon={<PackageOpen size={16} />}>
            <Link to="/versions/create">创建版本</Link>
          </Button>
        </div>
      </section>
    </div>
  )
}

/** 总览待办分组，统一标题、数量和跳转入口。 */
function TodoBlock({
  title,
  count,
  link,
  children,
}: {
  title: string
  count: number
  link: string
  children: ReactNode
}) {
  return (
    <section className="overview-todo-block">
      <div className="overview-todo-block__header">
        <span>{title}</span>
        <Link to={link}>{count} 项</Link>
      </div>
      {children}
    </section>
  )
}
