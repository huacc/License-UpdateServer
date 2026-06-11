import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  Button,
  Checkbox,
  Descriptions,
  Divider,
  Form,
  Input,
  Radio,
  Select,
  Steps,
  Tag,
  Typography,
  message,
} from 'antd'
import { PackageCheck, Rocket, UploadCloud } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { productsApi, versionsApi } from '@/shared/api'
import { ManifestPanel, SignatureBadge } from '@/shared/components/professional'
import { t } from '@/shared/i18n'
import type {
  DbMigrationInfo,
  PackageSignResultDTO,
  ProductRecord,
  ReleaseChannel,
  VersionRecord,
} from '@/shared/types'
import { logInfo } from '@/shared/utils/logger'
import './versions.css'

interface VersionDraftForm {
  version: string
  channel: ReleaseChannel
  releaseNotes: string
  minVersion: string
  maxVersion: string
  requiresEntitlement: boolean
  forceUpgrade: boolean
  rollbackAllowed: boolean
  dbMigrates: boolean
  migrationIncluded: boolean
  migrationScriptCount: number
}

const versionSteps = ['版本信息', '上传升级包', '兼容与资格', '确认发布']

const initialDraft: VersionDraftForm = {
  version: 'v2.4.0',
  channel: 'stable',
  releaseNotes: '新增授权状态追踪与升级包完整性校验',
  minVersion: 'v2.1.0',
  maxVersion: 'v2.3.9',
  requiresEntitlement: true,
  forceUpgrade: false,
  rollbackAllowed: false,
  dbMigrates: true,
  migrationIncluded: true,
  migrationScriptCount: 1,
}

/** 计算发布向导中的迁移脚本回显，确保缺少 migrations/ 时能在确认页阻断发布。 */
function buildMigrationInfo(draft: VersionDraftForm): DbMigrationInfo {
  return {
    present: draft.dbMigrates && draft.migrationIncluded,
    fromSchema: 2,
    toSchema: 3,
    reversible: draft.rollbackAllowed,
    scriptCount: draft.dbMigrates && draft.migrationIncluded ? draft.migrationScriptCount : 0,
  }
}

/** 将上传结果和本地迁移开关组合成 ManifestPanel 可展示的数据。 */
function buildManifestView(draft: VersionDraftForm, packageResult?: PackageSignResultDTO) {
  const migration = buildMigrationInfo(draft)
  return {
    fileSize: packageResult?.fileSize,
    checksum: packageResult?.checksum.value,
    manifestSigned: packageResult?.manifestSigned,
    releaseSequence: packageResult?.releaseSequence,
    dbMigration: migration,
  }
}

/** P13.3 创建版本、上传升级包、确认发布向导。 */
export function VersionPublishPage() {
  const queryClient = useQueryClient()
  const [messageApi, messageContextHolder] = message.useMessage()
  const [currentStep, setCurrentStep] = useState(0)
  const [draft, setDraft] = useState<VersionDraftForm>(initialDraft)
  const [selectedProductId, setSelectedProductId] = useState<string>()
  const [createdVersion, setCreatedVersion] = useState<VersionRecord>()
  const [packageResult, setPackageResult] = useState<PackageSignResultDTO>()
  const [publishedVersion, setPublishedVersion] = useState<VersionRecord>()

  const migrationInfo = useMemo(() => buildMigrationInfo(draft), [draft])
  const manifestView = useMemo(() => buildManifestView(draft, packageResult), [draft, packageResult])
  const migrationBlocked = draft.dbMigrates && !draft.migrationIncluded
  const productsQuery = useQuery({
    queryKey: ['p13-version-publish', 'products'],
    queryFn: () => productsApi.list({ pageSize: 100, status: 'active' }),
  })
  const products = useMemo(() => productsQuery.data?.items ?? [], [productsQuery.data?.items])
  const selectedProduct = products.find((item) => item.id === selectedProductId) ?? products[0]

  const createMutation = useMutation({
    mutationFn: () =>
      versionsApi.create({
        productId: selectedProduct?.id,
        version: draft.version,
        channel: draft.channel,
        compatRange: { min: draft.minVersion, max: draft.maxVersion },
        releaseNotes: draft.releaseNotes,
        rollbackAllowed: draft.rollbackAllowed,
        requiresEntitlement: draft.requiresEntitlement,
        dbMigration: {
          migrates: draft.dbMigrates,
          fromSchema: migrationInfo.fromSchema,
          toSchema: migrationInfo.toSchema,
          reversible: draft.rollbackAllowed,
          requiresDowntime: draft.dbMigrates && !draft.rollbackAllowed,
          notes: draft.releaseNotes,
        },
      }),
    onSuccess: (version) => {
      logInfo('version_create_success', {
        intent: '版本发布向导创建草稿版本',
        productId: selectedProduct?.id,
        version: version.version,
      })
      setCreatedVersion(version)
      messageApi.success('版本草稿已创建')
    },
  })

  const uploadMutation = useMutation({
    mutationFn: ({ versionId, file }: { versionId: string; file: File }) =>
      versionsApi.uploadPackage(versionId, {
        file,
        fileName: file.name,
        sizeBytes: file.size,
        sha256: '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08',
        dbMigrationScriptNames: draft.migrationIncluded ? ['migrations/20260611__ops_license_upgrade.sql'] : [],
        migrationsIncluded: draft.migrationIncluded,
        migrationCount: migrationInfo.scriptCount,
      }),
    onSuccess: (result) => {
      logInfo('version_package_upload_success', {
        intent: '升级包 checksum 与 manifest 签名完成',
        releaseSequence: result.releaseSequence,
      })
      setPackageResult(result)
      messageApi.success('升级包已签名')
    },
  })

  const publishMutation = useMutation({
    mutationFn: () => {
      if (!createdVersion) {
        throw new Error('版本草稿不存在')
      }
      logInfo('version_publish_submit', { intent: '提交版本发布终态操作', versionId: createdVersion.versionId })
      return versionsApi.publish(createdVersion.versionId)
    },
    onSuccess: async (version) => {
      setPublishedVersion(version)
      messageApi.success('版本已发布')
      await queryClient.invalidateQueries({ queryKey: ['p13-versions'] })
    },
  })

  /** 确保上传升级包前已经有服务端草稿版本。 */
  const ensureDraftVersion = async (): Promise<VersionRecord> => {
    if (createdVersion) {
      return createdVersion
    }
    const version = await createMutation.mutateAsync()
    return version
  }

  /** 读取升级包文件并触发 mock 上传签名流程。 */
  const handlePackageFile = async (file?: File) => {
    if (!file) {
      return
    }
    const version = await ensureDraftVersion()
    uploadMutation.mutate({ versionId: version.versionId, file })
  }

  const canMoveNext = currentStep !== 1 || Boolean(packageResult)
  const canPublish = Boolean(createdVersion && packageResult && !migrationBlocked)

  return (
    <div className="version-publish-page">
      {messageContextHolder}
      <Alert
        className="operation-small-screen-warning"
        message={t('responsive.operationWarning')}
        showIcon
        type="warning"
      />
      <div className="ops-grid">
        <section className="ops-panel ops-span-7">
          <div className="ops-panel-header">
            <strong>创建版本</strong>
            <Tag color={publishedVersion ? 'green' : packageResult ? 'blue' : 'default'}>
              {publishedVersion ? '已发布' : packageResult ? '已签名' : '草稿'}
            </Tag>
          </div>
          <div className="ops-panel-body version-wizard-main">
            <Steps current={currentStep} items={versionSteps.map((title) => ({ title }))} />
            <Divider />
            {currentStep === 0 && (
              <Form layout="vertical">
                <Form.Item label="产品" required>
                  <Select
                    loading={productsQuery.isLoading}
                    options={products.map((item: ProductRecord) => ({
                      label: `${item.name} / ${item.code}`,
                      value: item.id,
                    }))}
                    value={selectedProduct?.id}
                    onChange={(value) => {
                      setSelectedProductId(value)
                      setCreatedVersion(undefined)
                      setPackageResult(undefined)
                      setPublishedVersion(undefined)
                    }}
                  />
                </Form.Item>
                <Form.Item label="版本号" required>
                  <Input
                    value={draft.version}
                    onChange={(event) => setDraft((old) => ({ ...old, version: event.target.value }))}
                  />
                </Form.Item>
                <Form.Item label="发布通道" required>
                  <Select
                    options={[
                      { label: '稳定', value: 'stable' },
                      { label: 'Beta', value: 'beta' },
                      { label: '内部', value: 'internal' },
                    ]}
                    value={draft.channel}
                    onChange={(value) => setDraft((old) => ({ ...old, channel: value }))}
                  />
                </Form.Item>
                <Form.Item label="发布说明" required>
                  <Input.TextArea
                    rows={5}
                    value={draft.releaseNotes}
                    onChange={(event) => setDraft((old) => ({ ...old, releaseNotes: event.target.value }))}
                  />
                </Form.Item>
              </Form>
            )}

            {currentStep === 1 && (
              <div aria-busy={uploadMutation.isPending} className="version-upload-section">
                <label className="version-file-picker">
                  <UploadCloud size={18} />
                  <span>上传升级包文件</span>
                  <input
                    aria-label="上传升级包文件"
                    type="file"
                    accept=".tar,.tar.gz,.zip"
                    onChange={(event) => void handlePackageFile(event.target.files?.[0])}
                  />
                </label>
                {uploadMutation.isPending && <Alert message="升级包上传与签名中" showIcon type="info" />}
                {packageResult && (
                  <ManifestPanel
                    version={draft.version}
                    channel={draft.channel}
                    checksum={manifestView.checksum}
                    dbMigration={manifestView.dbMigration}
                    fileSize={manifestView.fileSize}
                    manifestSigned={manifestView.manifestSigned}
                    releaseSequence={manifestView.releaseSequence}
                    requiresEntitlement={draft.requiresEntitlement}
                    compatRange={{ min: draft.minVersion, max: draft.maxVersion }}
                  />
                )}
              </div>
            )}

            {currentStep === 2 && (
              <Form layout="vertical">
                <Form.Item label="最低可升级版本" required>
                  <Input
                    value={draft.minVersion}
                    onChange={(event) => setDraft((old) => ({ ...old, minVersion: event.target.value }))}
                  />
                </Form.Item>
                <Form.Item label="最高可升级版本">
                  <Input
                    value={draft.maxVersion}
                    onChange={(event) => setDraft((old) => ({ ...old, maxVersion: event.target.value }))}
                  />
                </Form.Item>
                <Form.Item label="是否需要 License 权益" required>
                  <Radio.Group
                    value={draft.requiresEntitlement}
                    onChange={(event) => setDraft((old) => ({ ...old, requiresEntitlement: event.target.value }))}
                  >
                    <Radio value>是</Radio>
                    <Radio value={false}>否</Radio>
                  </Radio.Group>
                </Form.Item>
                <Form.Item label="是否强制升级" required>
                  <Radio.Group
                    value={draft.forceUpgrade}
                    onChange={(event) => setDraft((old) => ({ ...old, forceUpgrade: event.target.value }))}
                  >
                    <Radio value>是</Radio>
                    <Radio value={false}>否</Radio>
                  </Radio.Group>
                </Form.Item>
                <Form.Item>
                  <Checkbox
                    checked={draft.rollbackAllowed}
                    onChange={(event) => setDraft((old) => ({ ...old, rollbackAllowed: event.target.checked }))}
                  >
                    允许回滚包（rollback_allowed）
                  </Checkbox>
                </Form.Item>
                <Form.Item>
                  <Checkbox
                    checked={draft.dbMigrates}
                    onChange={(event) => setDraft((old) => ({ ...old, dbMigrates: event.target.checked }))}
                  >
                    声明 db_migration.migrates=true
                  </Checkbox>
                </Form.Item>
                <Form.Item>
                  <Checkbox
                    checked={draft.migrationIncluded}
                    onChange={(event) => setDraft((old) => ({ ...old, migrationIncluded: event.target.checked }))}
                  >
                    包含 migrations/ 目录
                  </Checkbox>
                </Form.Item>
                {migrationBlocked && (
                  <Alert
                    message="声明 db_migration.migrates=true 但缺少 migrations/ 目录，禁止发布"
                    showIcon
                    type="error"
                  />
                )}
              </Form>
            )}

            {currentStep === 3 && (
              <div className="version-confirm">
                {migrationBlocked && (
                  <Alert
                    message="声明 db_migration.migrates=true 但缺少 migrations/ 目录，禁止发布"
                    showIcon
                    type="error"
                  />
                )}
                <Descriptions
                  column={1}
                  items={[
                    { key: 'version', label: '版本号', children: draft.version },
                    { key: 'product', label: '产品', children: selectedProduct?.name ?? '-' },
                    { key: 'channel', label: '发布通道', children: draft.channel },
                    { key: 'compat', label: '兼容范围', children: `${draft.minVersion} - ${draft.maxVersion}` },
                    {
                      key: 'releaseSequence',
                      label: 'release_sequence',
                      children: packageResult?.releaseSequence ?? '-',
                    },
                    { key: 'rollback', label: 'rollback_allowed', children: draft.rollbackAllowed ? 'true' : 'false' },
                    {
                      key: 'migration',
                      label: '迁移脚本',
                      children: migrationInfo.present
                        ? `${migrationInfo.scriptCount} 个（已纳入 checksum）`
                        : '0 个（缺少 migrations/）',
                    },
                    {
                      key: 'signature',
                      label: 'manifest 签名',
                      children: <SignatureBadge signed={Boolean(packageResult?.manifestSigned)} algorithm="Ed25519" />,
                    },
                  ]}
                  size="small"
                />
              </div>
            )}

            <div className="version-wizard-actions">
              <Button disabled={currentStep === 0} onClick={() => setCurrentStep((old) => Math.max(0, old - 1))}>
                上一步
              </Button>
              {currentStep < versionSteps.length - 1 ? (
                <Button type="primary" disabled={!canMoveNext} onClick={() => setCurrentStep((old) => old + 1)}>
                  下一步
                </Button>
              ) : (
                <Button
                  icon={<Rocket size={16} />}
                  type="primary"
                  disabled={!canPublish}
                  loading={publishMutation.isPending}
                  onClick={() => publishMutation.mutate()}
                >
                  发布
                </Button>
              )}
            </div>
          </div>
        </section>

        <section className="ops-panel ops-span-5">
          <div className="ops-panel-header">
            <strong>发布摘要</strong>
            <SignatureBadge signed={Boolean(packageResult?.manifestSigned)} algorithm="Ed25519" />
          </div>
          <div className="ops-panel-body">
            <ManifestPanel
              version={draft.version}
              channel={draft.channel}
              checksum={manifestView.checksum}
              dbMigration={manifestView.dbMigration}
              fileSize={manifestView.fileSize}
              manifestSigned={manifestView.manifestSigned}
              releaseSequence={manifestView.releaseSequence}
              requiresEntitlement={draft.requiresEntitlement}
              compatRange={{ min: draft.minVersion, max: draft.maxVersion }}
            />
            <Descriptions
              column={1}
              items={[{ key: 'product', label: '产品', children: selectedProduct?.name ?? '-' }]}
              size="small"
            />
            <div className="version-result-actions">
              {publishedVersion && (
                <>
                  <Typography.Text code>{publishedVersion.versionId}</Typography.Text>
                  <Button icon={<PackageCheck size={16} />} type="primary">
                    <Link to="/versions">查看版本列表</Link>
                  </Button>
                </>
              )}
            </div>
          </div>
        </section>
      </div>
    </div>
  )
}
