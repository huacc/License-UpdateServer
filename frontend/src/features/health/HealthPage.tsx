import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Descriptions, List, Statistic, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { Database, FolderCheck, HeartPulse, KeyRound, RefreshCw, TriangleAlert } from 'lucide-react'

import { healthApi } from '@/shared/api'
import { StatusBadge } from '@/shared/components/StatusBadge/StatusBadge'
import type { HealthDTO } from '@/shared/types'
import { t } from '@/shared/i18n'
import { logInfo } from '@/shared/utils/logger'
import { formatDateTime } from '@/shared/utils/time'
import './health.css'

type HealthCheckItem = HealthDTO['checks'][number]

/** 将字节数格式化为运维页面可读容量。 */
function formatBytes(bytes: number): string {
  if (bytes >= 1024 ** 3) {
    return `${(bytes / 1024 ** 3).toFixed(1)} GB`
  }
  if (bytes >= 1024 ** 2) {
    return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  }
  return `${bytes} B`
}

/** 将健康检查状态映射为统一状态徽章状态。 */
function toBadgeState(status: HealthCheckItem['status']) {
  if (status === 'ok') {
    return 'verified'
  }
  if (status === 'warn') {
    return 'pending'
  }
  return 'failed'
}

/** 判断管理健康检查是否存在需要运营关注的异常或降级项。 */
function hasHealthWarning(data?: HealthDTO): boolean {
  return Boolean(
    data &&
    (data.status !== 'ok' ||
      !data.database.connected ||
      !data.storage.writable ||
      !data.keystore.loaded ||
      data.recentFailures.count > 0 ||
      data.checks.some((item) => item.status !== 'ok')),
  )
}

/** 服务健康页，追溯 UI §4.8 与后端详设 §10.3 管理健康检查。 */
export function HealthPage() {
  const healthQuery = useQuery({ queryKey: ['p14-health'], queryFn: () => healthApi.get() })
  const health = healthQuery.data
  const warning = hasHealthWarning(health)

  const columns: ColumnsType<HealthCheckItem> = [
    { title: '检查项', dataIndex: 'name', width: 180 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 120,
      render: (value: HealthCheckItem['status']) => (
        <StatusBadge state={toBadgeState(value)} text={value === 'ok' ? '正常' : value === 'warn' ? '告警' : '异常'} />
      ),
    },
    { title: '详情', dataIndex: 'detail' },
  ]

  /** 手动刷新健康检查，记录调用意图但不记录敏感运行时内容。 */
  const handleRefresh = () => {
    logInfo('health_page_refresh', { intent: '手动刷新服务健康检查' })
    void healthQuery.refetch()
  }

  return (
    <div className="health-page">
      {warning && (
        <Alert
          aria-live="polite"
          className="health-warning"
          description="请优先检查最近失败任务、存储可写状态与 KeyStore 加载状态。"
          icon={<TriangleAlert size={18} />}
          message={t('health.warning')}
          showIcon
          type="warning"
        />
      )}

      <section className="ops-panel">
        <div className="ops-panel-header">
          <strong>{t('health.title')}</strong>
          <Button
            aria-label={t('health.refresh')}
            icon={<RefreshCw size={16} />}
            loading={healthQuery.isFetching}
            onClick={handleRefresh}
            size="small"
          >
            {t('health.refresh')}
          </Button>
        </div>
        <div className="ops-panel-body">
          <div className="health-summary-grid">
            <section className="health-summary-item" aria-label="服务状态">
              <HeartPulse size={18} />
              <Statistic
                title="服务状态"
                value={health?.service.status === 'up' ? '运行中' : '不可用'}
                suffix={health ? `uptime ${health.service.uptimeDays}d` : undefined}
              />
            </section>
            <section className="health-summary-item" aria-label="数据库连接">
              <Database size={18} />
              <Statistic
                title="数据库连接"
                value={health?.database.connected ? '已连接' : '不可用'}
                suffix={health ? `${health.database.latencyMs}ms` : undefined}
              />
            </section>
            <section className="health-summary-item" aria-label="文件存储">
              <FolderCheck size={18} />
              <Statistic
                title="文件存储"
                value={health?.storage.writable ? '可写' : '不可写'}
                suffix={health ? `剩余 ${formatBytes(health.storage.freeBytes)}` : undefined}
              />
            </section>
            <section className="health-summary-item" aria-label="最近失败任务">
              <TriangleAlert size={18} />
              <Statistic
                title="最近失败任务"
                value={health?.recentFailures.count ?? 0}
                suffix={health?.recentFailures.window}
              />
            </section>
          </div>
        </div>
      </section>

      <div className="ops-grid">
        <section className="ops-panel ops-span-5">
          <div className="ops-panel-header">
            <strong>运行环境</strong>
            <Tag color={health?.status === 'ok' ? 'green' : 'orange'}>{health?.status ?? 'loading'}</Tag>
          </div>
          <div className="ops-panel-body">
            <Descriptions
              column={1}
              items={[
                { key: 'environment', label: '环境', children: health?.environment ?? '-' },
                { key: 'serverTime', label: '服务端时间', children: formatDateTime(health?.serverTime) },
                { key: 'databasePool', label: '数据库连接池', children: health?.database.pool ?? '-' },
                { key: 'storagePath', label: '存储路径', children: health?.storage.path ?? '-' },
                {
                  key: 'keystore',
                  label: 'KeyStore',
                  children: (
                    <span className="health-keystore">
                      <KeyRound size={14} />
                      {health?.keystore.loaded ? `已加载 ${health.keystore.keyId}` : '未加载'}
                    </span>
                  ),
                },
              ]}
              size="small"
            />
            <Typography.Paragraph className="health-secret-note" type="secondary">
              KeyStore 仅展示 key_id 和加载状态，不返回私钥内容。
            </Typography.Paragraph>
          </div>
        </section>

        <section className="ops-panel ops-span-7">
          <div className="ops-panel-header">
            <strong>最近失败样本</strong>
          </div>
          <div className="ops-panel-body">
            <List
              dataSource={health?.recentFailures.samples ?? []}
              locale={{ emptyText: '近窗口内无失败任务' }}
              renderItem={(item) => <List.Item>{item}</List.Item>}
            />
          </div>
        </section>
      </div>

      <section className="ops-panel">
        <div className="ops-panel-header">
          <strong>健康检查明细</strong>
        </div>
        <div className="ops-panel-body">
          <Table<HealthCheckItem>
            columns={columns}
            dataSource={health?.checks ?? []}
            loading={healthQuery.isLoading}
            pagination={false}
            rowKey="name"
            scroll={{ x: 720 }}
            size="middle"
          />
        </div>
      </section>
    </div>
  )
}
