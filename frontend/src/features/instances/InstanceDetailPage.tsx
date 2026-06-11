import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Button, Descriptions, Empty, List, Skeleton, Space, Tabs, Tag, Typography, message } from 'antd'
import { Ban, KeyRound, RefreshCw, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { useParams } from 'react-router-dom'

import { auditsApi, instancesApi } from '@/shared/api'
import {
  AuditTrailLink,
  DangerConfirmDialog,
  LeaseCountdown,
  LicenseStatusBadge,
  SignatureBadge,
} from '@/shared/components/professional'
import type { AuditEntry, InstanceCredentialStatus, InstanceDetailData } from '@/shared/types'
import { formatDateTime, formatFingerprintDigest, formatRelativeTime } from '@/shared/utils/time'
import './instance-detail.css'

type CredentialAction = 'revoke' | 'reset' | null

const credentialStatusText: Record<InstanceCredentialStatus, string> = {
  active: '有效',
  grace: '宽限期',
  revoked: '已吊销',
  expired: '已过期',
  missing: '未下发',
}

const credentialStatusColor: Record<InstanceCredentialStatus, string> = {
  active: 'green',
  grace: 'orange',
  revoked: 'red',
  expired: 'red',
  missing: 'default',
}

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

/** 实例详情页，追溯 UI 设计文档 4.3 的全部信息块。 */
export function InstanceDetailPage() {
  const { instanceId = 'inst_cmb_prod' } = useParams()
  const queryClient = useQueryClient()
  const [messageApi, messageContextHolder] = message.useMessage()
  const [credentialAction, setCredentialAction] = useState<CredentialAction>(null)

  const instanceQuery = useQuery({
    queryKey: ['instance-detail', instanceId],
    queryFn: () => instancesApi.get(instanceId),
  })

  const auditsQuery = useQuery({
    queryKey: ['instance-detail', instanceId, 'audits'],
    queryFn: () => auditsApi.list({ objectType: 'instance', objectId: instanceId, pageSize: 20 }),
  })

  const revokeCredentialMutation = useMutation({
    mutationFn: () => instancesApi.revokeCredential(instanceId),
    onSuccess: async () => {
      messageApi.success('实例凭据已吊销')
      setCredentialAction(null)
      await queryClient.invalidateQueries({ queryKey: ['instance-detail', instanceId] })
    },
  })

  const resetActivationMutation = useMutation({
    mutationFn: () => instancesApi.resetActivationQuota(instanceId),
    onSuccess: async () => {
      messageApi.success('激活配额已重置')
      setCredentialAction(null)
      await queryClient.invalidateQueries({ queryKey: ['instance-detail', instanceId] })
    },
  })

  if (instanceQuery.isLoading) {
    return <Skeleton active paragraph={{ rows: 10 }} />
  }

  if (!instanceQuery.data) {
    return <Empty description="实例不存在" />
  }

  const instance = instanceQuery.data
  const relatedAudits = (auditsQuery.data?.items ?? []).filter(
    (item) => !item.instanceId || item.instanceId === instance.id,
  )

  return (
    <div className="instance-detail-page">
      {messageContextHolder}
      <section className="ops-panel instance-detail-hero">
        <div>
          <Typography.Title level={3}>{instance.name}</Typography.Title>
          <Typography.Text type="secondary">
            {instance.customerName} / {instance.environment} / {instance.status === 'active' ? '启用' : '停用'}
          </Typography.Text>
        </div>
        <Space>
          <Tag color={instance.status === 'active' ? 'green' : 'red'}>
            {instance.status === 'active' ? '启用' : '停用'}
          </Tag>
          <AuditTrailLink
            direction="page"
            objectId={instance.id}
            objectType="instance"
            requestId={instance.auditRequestId}
          />
        </Space>
      </section>

      <Tabs
        items={[
          {
            key: 'overview',
            label: '概览',
            children: <OverviewTab instance={instance} onCredentialAction={setCredentialAction} />,
          },
          {
            key: 'licenses',
            label: 'License 历史',
            children: <LicenseHistoryTab instance={instance} />,
          },
          {
            key: 'leases',
            label: '续租记录',
            children: <LeaseRecordsTab instance={instance} />,
          },
          {
            key: 'audits',
            label: '审计',
            children: <AuditTab audits={relatedAudits} loading={auditsQuery.isLoading} />,
          },
        ]}
      />

      <DangerConfirmDialog
        action="deactivate_instance"
        confirmKeyword={instance.name}
        impactText="吊销 instance_token 后，该实例后续请求必须重新激活或重置配额。"
        onCancel={() => setCredentialAction(null)}
        onConfirm={() => revokeCredentialMutation.mutateAsync().then(() => undefined)}
        open={credentialAction === 'revoke'}
        targetLabel={instance.name}
        title="吊销实例凭据"
      />

      <DangerConfirmDialog
        action="deactivate_instance"
        confirmKeyword={instance.name}
        impactText="重置激活配额会生成新的实例凭据状态，并写入审计。"
        onCancel={() => setCredentialAction(null)}
        onConfirm={() => resetActivationMutation.mutateAsync().then(() => undefined)}
        open={credentialAction === 'reset'}
        targetLabel={instance.name}
        title="重置激活配额"
      />
    </div>
  )
}

/** 渲染实例详情概览标签页。 */
function OverviewTab({
  instance,
  onCredentialAction,
}: {
  instance: InstanceDetailData
  onCredentialAction: (action: CredentialAction) => void
}) {
  return (
    <div className="instance-detail-grid">
      <section className="ops-panel">
        <div className="ops-panel-header">
          <strong>当前 License</strong>
          {instance.currentLicense ? (
            <LicenseStatusBadge
              daysRemaining={instance.currentLicense.daysRemaining}
              state={instance.currentLicense.state}
            />
          ) : (
            <LicenseStatusBadge state="inactive" />
          )}
        </div>
        <div className="ops-panel-body">
          {instance.currentLicense ? (
            <>
              <Descriptions
                column={1}
                items={[
                  { key: 'licenseId', label: 'License ID', children: instance.currentLicense.licenseId },
                  { key: 'edition', label: '授权版本', children: instance.currentLicense.edition },
                  { key: 'issuedAt', label: '签发时间', children: formatDateTime(instance.currentLicense.issuedAt) },
                  { key: 'expiresAt', label: '到期时间', children: formatDateTime(instance.currentLicense.expiresAt) },
                  { key: 'days', label: '剩余天数', children: `${instance.currentLicense.daysRemaining} 天` },
                  { key: 'maxUsers', label: '最大用户数', children: instance.currentLicense.maxUsers },
                  { key: 'features', label: '功能开关', children: instance.currentLicense.features.join(', ') },
                  {
                    key: 'signature',
                    label: '签名算法',
                    children: <SignatureBadge algorithm={instance.currentLicense.signatureAlgorithm} state="signed" />,
                  },
                ]}
                size="small"
              />
              <div className="instance-detail-actions">
                <AuditTrailLink
                  direction="page"
                  objectId={instance.currentLicense.licenseId}
                  objectType="license"
                  requestId={instance.auditRequestId}
                />
              </div>
            </>
          ) : (
            <Alert message="该实例尚未激活 License" showIcon type="warning" />
          )}
        </div>
      </section>

      <section className="ops-panel">
        <div className="ops-panel-header">
          <strong>机器绑定</strong>
          <ShieldCheck size={18} />
        </div>
        <div className="ops-panel-body">
          <Descriptions
            column={1}
            items={[
              {
                key: 'fingerprint',
                label: '指纹摘要',
                children: (
                  <span className="fingerprint-text">
                    {formatFingerprintDigest(
                      instance.machineBinding?.fingerprintDigest ?? instance.fingerprintHash,
                      12,
                    )}
                  </span>
                ),
              },
              {
                key: 'schema',
                label: '指纹 schema 版本',
                children: instance.machineBinding?.fingerprintSchemaVersion ?? '-',
              },
              { key: 'policy', label: '容忍策略', children: instance.machineBinding?.tolerancePolicy ?? '-' },
              { key: 'verified', label: '最近核验', children: formatDateTime(instance.machineBinding?.lastVerifiedAt) },
              {
                key: 'result',
                label: '核验结果',
                children: instance.machineBinding?.lastVerifyResult === 'pass' ? '通过' : '未核验',
              },
              {
                key: 'imported',
                label: '机器码导入',
                children: formatDateTime(instance.machineBinding?.machineCodeImportedAt),
              },
            ]}
            size="small"
          />
          <Alert
            className="instance-detail-note"
            message="页面仅展示指纹摘要，不提供完整指纹复制入口。"
            showIcon
            type="info"
          />
        </div>
      </section>

      <section className="ops-panel">
        <div className="ops-panel-header">
          <strong>运行状态</strong>
          <RefreshCw size={18} />
        </div>
        <div className="ops-panel-body">
          <Descriptions
            column={1}
            items={[
              {
                key: 'version',
                label: '当前版本',
                children: instance.runtime?.currentVersion ?? instance.currentVersion ?? '-',
              },
              {
                key: 'heartbeat',
                label: '最近心跳',
                children: `${formatDateTime(instance.runtime?.lastHeartbeatAt)} / ${formatRelativeTime(instance.runtime?.lastHeartbeatAt)}`,
              },
              { key: 'lastLease', label: '上次续租', children: formatDateTime(instance.runtime?.lastLeaseAt) },
              { key: 'leaseStatus', label: '租约状态', children: instance.runtime?.leaseStatus ?? '-' },
            ]}
            size="small"
          />
          <LeaseCountdown
            leaseExpiresAt={instance.credential.expiresAt}
            leaseVersion={instance.runtime?.leaseVersion ?? instance.leaseVersion}
            lastRenewedAt={instance.runtime?.lastLeaseAt ?? undefined}
            renewIntervalSec={86400}
            trustedServerTime={instance.trustedServerTime}
          />
        </div>
      </section>

      <section className="ops-panel">
        <div className="ops-panel-header">
          <strong>实例凭据</strong>
          <KeyRound size={18} />
        </div>
        <div className="ops-panel-body">
          <Descriptions
            column={1}
            items={[
              {
                key: 'status',
                label: 'instance_token 状态',
                children: (
                  <Tag color={credentialStatusColor[instance.credential.status]}>
                    {credentialStatusText[instance.credential.status]}
                  </Tag>
                ),
              },
              {
                key: 'token',
                label: '脱敏 token',
                children: instance.credential.instanceToken?.maskedValue ?? '-',
              },
              { key: 'suffix', label: '末 4 位', children: instance.credential.instanceToken?.visibleSuffix ?? '-' },
              { key: 'issuedAt', label: '下发时间', children: formatDateTime(instance.credential.issuedAt) },
              { key: 'expiresAt', label: '租约到期', children: formatDateTime(instance.credential.expiresAt) },
              { key: 'rotatedAt', label: '最近轮换', children: formatDateTime(instance.credential.lastRotatedAt) },
            ]}
            size="small"
          />
          <div className="instance-detail-actions">
            <Button
              danger
              disabled={instance.credential.status === 'revoked' || instance.credential.status === 'missing'}
              icon={<Ban size={16} />}
              onClick={() => onCredentialAction('revoke')}
            >
              吊销凭据
            </Button>
            <Button icon={<RefreshCw size={16} />} onClick={() => onCredentialAction('reset')}>
              重置激活配额
            </Button>
          </div>
        </div>
      </section>

      <section className="ops-panel">
        <div className="ops-panel-header">
          <strong>基础信息</strong>
        </div>
        <div className="ops-panel-body">
          <Descriptions
            column={1}
            items={[
              { key: 'id', label: '实例 ID', children: instance.id },
              { key: 'customer', label: '客户', children: instance.customerName },
              { key: 'environment', label: '环境', children: instance.environment },
              { key: 'contact', label: '联系人', children: instance.contact ?? '-' },
              { key: 'note', label: '备注', children: instance.note ?? '-' },
            ]}
            size="small"
          />
        </div>
      </section>
    </div>
  )
}

/** 渲染 License 历史标签页，P12 阶段展示当前 License 的可追溯摘要。 */
function LicenseHistoryTab({ instance }: { instance: InstanceDetailData }) {
  if (!instance.currentLicense) {
    return <Empty description="暂无 License 历史" />
  }
  return (
    <List
      dataSource={[instance.currentLicense]}
      renderItem={(item) => (
        <List.Item>
          <List.Item.Meta
            title={`${item.licenseId} / ${item.edition}`}
            description={`签发 ${formatDateTime(item.issuedAt)}，到期 ${formatDateTime(item.expiresAt)}`}
          />
          <LicenseStatusBadge daysRemaining={item.daysRemaining} state={item.state} />
        </List.Item>
      )}
    />
  )
}

/** 渲染续租记录标签页，P12 阶段展示最近一次续租与当前租约版本。 */
function LeaseRecordsTab({ instance }: { instance: InstanceDetailData }) {
  return (
    <List
      dataSource={[
        {
          version: instance.runtime?.leaseVersion ?? instance.leaseVersion ?? 0,
          lastLeaseAt: instance.runtime?.lastLeaseAt,
          status: instance.runtime?.leaseStatus ?? 'unknown',
        },
      ]}
      renderItem={(item) => (
        <List.Item>
          <List.Item.Meta
            title={`租约版本 ${item.version}`}
            description={`续租时间 ${formatDateTime(item.lastLeaseAt)}`}
          />
          <Tag>{item.status}</Tag>
        </List.Item>
      )}
    />
  )
}

/** 渲染实例审计标签页。 */
function AuditTab({ audits, loading }: { audits: AuditEntry[]; loading: boolean }) {
  return (
    <List
      loading={loading}
      locale={{ emptyText: '暂无审计记录' }}
      dataSource={audits}
      renderItem={(item) => (
        <List.Item
          actions={[
            <AuditTrailLink
              key={item.id}
              direction="page"
              label="追溯"
              objectId={item.instanceId}
              objectType="instance"
              requestId={item.requestId}
            />,
          ]}
        >
          <List.Item.Meta
            title={`${formatDateTime(item.occurredAt)} ${auditActionText[item.action]}`}
            description={`${item.operator} / ${item.result === 'success' ? '成功' : '失败'} / ${item.paramsDigest ?? '-'}`}
          />
        </List.Item>
      )}
    />
  )
}
