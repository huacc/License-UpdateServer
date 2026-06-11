import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Alert,
  Button,
  Checkbox,
  Descriptions,
  Divider,
  Form,
  Input,
  InputNumber,
  Radio,
  Segmented,
  Select,
  Space,
  Steps,
  Tag,
  Typography,
  message,
} from 'antd'
import { Download, FileKey2, ShieldCheck, UploadCloud } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'

import { customersApi, instancesApi, licensesApi, productsApi } from '@/shared/api'
import { MachineCodeVerifyCard, SignatureBadge } from '@/shared/components/professional'
import { t } from '@/shared/i18n'
import type {
  CustomerRecord,
  FeatureFlag,
  InstanceRecord,
  LicenseDownloadDTO,
  LicenseIssueResultDTO,
  MachineCodeParseDTO,
  ProductRecord,
} from '@/shared/types'
import { logInfo } from '@/shared/utils/logger'
import './licenses.css'

type IssueMode = 'online' | 'offline'
type StepKey = 'target' | 'machine' | 'entitlement' | 'degradation' | 'confirm'

interface IssueStep {
  key: StepKey
  title: string
}

interface EntitlementState {
  edition: 'trial' | 'standard' | 'enterprise'
  validityPreset: 'trial_30d' | '6m' | '1y' | 'custom'
  validFrom: string
  validUntil: string
  maxUsers: number
  features: FeatureFlag[]
  leaseRequired: boolean
}

interface DegradationState {
  expiringSoonDays: number
  leaseIntervalHours: number
  gracePeriodHours: number
  graceMaxConcurrency: number
  graceDailyTranslationLimit: number
  restrictedOnGraceEnd: boolean
}

const editionOptions = [
  { label: '试用版', value: 'trial' },
  { label: '标准版', value: 'standard' },
  { label: '企业版', value: 'enterprise' },
]

const featureOptions = [
  { label: '高级模型', value: 'advanced_model' },
  { label: '批量翻译', value: 'batch_translation' },
  { label: '术语导出', value: 'termbase_export' },
  { label: '自定义 Prompt', value: 'custom_prompt' },
]

const validityPresetOptions = [
  { label: '试用 30 天', value: 'trial_30d' },
  { label: '6 个月', value: '6m' },
  { label: '1 年', value: '1y' },
  { label: '自定义', value: 'custom' },
]

const initialEntitlement: EntitlementState = {
  edition: 'enterprise',
  validityPreset: '1y',
  validFrom: '2026-06-11',
  validUntil: '2027-06-11',
  maxUsers: 50,
  features: ['advanced_model', 'batch_translation', 'termbase_export'],
  leaseRequired: true,
}

const initialDegradation: DegradationState = {
  expiringSoonDays: 15,
  leaseIntervalHours: 168,
  gracePeriodHours: 336,
  graceMaxConcurrency: 1,
  graceDailyTranslationLimit: 5,
  restrictedOnGraceEnd: true,
}

/** 根据当前签发模式生成步骤列表，离线路径额外插入机器码核验步骤。 */
function buildSteps(mode: IssueMode): IssueStep[] {
  const baseSteps: IssueStep[] = [
    { key: 'target', title: '客户与实例' },
    { key: 'entitlement', title: '授权权益' },
    { key: 'degradation', title: '降级策略' },
    { key: 'confirm', title: '确认签发' },
  ]
  if (mode === 'offline') {
    return [baseSteps[0], { key: 'machine', title: '机器码核验' }, ...baseSteps.slice(1)]
  }
  return baseSteps
}

/** 根据有效期快捷选项计算到期日，避免运营人员手算日期。 */
function resolveValidUntil(preset: EntitlementState['validityPreset']): string {
  if (preset === 'trial_30d') {
    return '2026-07-11'
  }
  if (preset === '6m') {
    return '2026-12-11'
  }
  if (preset === '1y') {
    return '2027-06-11'
  }
  return initialEntitlement.validUntil
}

/** 把后端签发结果归一为终态提示文案。 */
function buildIssueResultText(mode: IssueMode, result?: LicenseIssueResultDTO): string {
  if (!result) {
    return '待签发'
  }
  return mode === 'offline' ? '离线 License 已生成' : 'License 已签发并激活'
}

/** 把后端返回的签名 License 载荷保存为本地 JSON 文件。 */
function downloadLicenseFile(payload: LicenseDownloadDTO) {
  logInfo('license_issue_download_file', {
    intent: '把后端签名 License 载荷写入浏览器下载文件',
    licenseId: payload.licenseId,
  })
  const blob = new Blob([JSON.stringify(payload.signedPayload, null, 2)], { type: 'application/json;charset=utf-8' })
  const objectUrl = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = `${payload.licenseId || 'license'}.license.json`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(objectUrl)
}

/** License 在线/离线签发向导，追溯 UI §4.4 与执行计划 P13.1。 */
export function LicenseIssuePage() {
  const location = useLocation()
  const navigate = useNavigate()
  const [messageApi, messageContextHolder] = message.useMessage()
  const mode: IssueMode = location.pathname.includes('offline') ? 'offline' : 'online'
  const steps = useMemo(() => buildSteps(mode), [mode])
  const [currentStep, setCurrentStep] = useState(0)
  const currentKey = steps[currentStep]?.key ?? 'target'
  const [selectedProductId, setSelectedProductId] = useState<string>()
  const [selectedCustomerId, setSelectedCustomerId] = useState<string>()
  const [selectedInstanceId, setSelectedInstanceId] = useState<string>()
  const [machineCode, setMachineCode] = useState<MachineCodeParseDTO>()
  const [machineCodeContent, setMachineCodeContent] = useState<string>()
  const [machineCodeFileName, setMachineCodeFileName] = useState<string>()
  const [entitlement, setEntitlement] = useState<EntitlementState>(initialEntitlement)
  const [degradation, setDegradation] = useState<DegradationState>(initialDegradation)
  const [issueResult, setIssueResult] = useState<LicenseIssueResultDTO>()

  const productsQuery = useQuery({
    queryKey: ['p13-issue', 'products'],
    queryFn: () => productsApi.list({ pageSize: 100, status: 'active' }),
  })
  const products = useMemo(() => productsQuery.data?.items ?? [], [productsQuery.data?.items])
  const selectedProduct = products.find((item) => item.id === selectedProductId) ?? products[0]

  const customersQuery = useQuery({
    queryKey: ['p13-issue', 'customers'],
    queryFn: () => customersApi.list({ pageSize: 100, customerType: 'end_customer' }),
  })
  const customers = useMemo(() => customersQuery.data?.items ?? [], [customersQuery.data?.items])
  const selectedCustomer = customers.find((item) => item.id === selectedCustomerId) ?? customers[0]

  const instancesQuery = useQuery({
    queryKey: ['p13-issue', 'instances', selectedCustomer?.id, selectedProduct?.id],
    queryFn: () =>
      instancesApi.list({ customerId: selectedCustomer?.id, productId: selectedProduct?.id, pageSize: 100 }),
    enabled: Boolean(selectedCustomer?.id && selectedProduct?.id),
  })
  const instances = useMemo(() => instancesQuery.data?.items ?? [], [instancesQuery.data?.items])
  const selectedInstance = instances.find((item) => item.id === selectedInstanceId) ?? instances[0]
  const leaseRequired = mode === 'offline' ? false : entitlement.leaseRequired
  const canUseMachineCode =
    mode === 'online' ||
    (machineCode?.verdict === 'valid' && (!machineCode.instanceId || machineCode.instanceId === selectedInstance?.id))

  const parseMachineCodeMutation = useMutation({
    mutationFn: (payload: { content: string; fileName: string }) => licensesApi.parseMachineCode(payload),
    onSuccess: (result, payload) => {
      logInfo('license_issue_machine_code_parsed', {
        intent: '完成离线机器码解析并进入核验展示',
        fileName: payload.fileName,
      })
      setMachineCode(result)
      setMachineCodeFileName(payload.fileName)
      messageApi.success('机器码已解析')
    },
  })

  const issueMutation = useMutation({
    mutationFn: () => {
      if (!selectedCustomer || !selectedInstance) {
        throw new Error('客户或实例未选择')
      }
      const payload = {
        mode,
        customerId: selectedCustomer.id,
        productId: selectedProduct?.id,
        instanceId: selectedInstance.id,
        edition: entitlement.edition,
        validFrom: entitlement.validFrom,
        validUntil: entitlement.validUntil,
        maxUsers: entitlement.maxUsers,
        features: entitlement.features,
        leaseRequired,
        machineCode: machineCodeContent,
        machineCodeVerdict: machineCode?.verdict,
        degradationPolicy: {
          mode,
          expiringSoonDays: degradation.expiringSoonDays,
          leaseIntervalHours: leaseRequired ? degradation.leaseIntervalHours : 0,
          gracePeriodHours: leaseRequired ? degradation.gracePeriodHours : 0,
          graceMaxConcurrency: degradation.graceMaxConcurrency,
          graceDailyTranslationLimit: degradation.graceDailyTranslationLimit,
          restrictedOnGraceEnd: degradation.restrictedOnGraceEnd,
        },
      }
      logInfo('license_issue_submit', {
        intent: '提交 License 签发向导终态请求',
        mode,
        instanceId: selectedInstance.id,
        productId: selectedProduct?.id,
      })
      return mode === 'offline' ? licensesApi.issueOffline(payload) : licensesApi.issue(payload)
    },
    onSuccess: (result) => {
      setIssueResult(result)
      messageApi.success(mode === 'offline' ? '离线 License 已生成' : 'License 已签发')
    },
  })

  const downloadMutation = useMutation({
    mutationFn: (licenseId: string) => licensesApi.download(licenseId),
    onSuccess: (payload) => {
      downloadLicenseFile(payload)
      messageApi.success('License 文件已下载')
    },
  })

  /** 切换在线/离线路由并重置当前步骤，保证两条签发路径互不串状态。 */
  const handleModeChange = (nextMode: IssueMode) => {
    logInfo('license_issue_mode_change', { intent: '切换 License 签发模式', nextMode })
    setCurrentStep(0)
    setIssueResult(undefined)
    setMachineCodeContent(undefined)
    navigate(nextMode === 'offline' ? '/licenses/offline-issue' : '/licenses/issue')
  }

  /** 读取上传的机器码文件内容并调用管理面解析 API。 */
  const handleMachineCodeFile = async (file?: File) => {
    if (!file) {
      return
    }
    const content = await file.text()
    setMachineCodeContent(content)
    parseMachineCodeMutation.mutate({ content, fileName: file.name })
  }

  /** 更新有效期快捷选项并同步到期日。 */
  const handleValidityPresetChange = (value: EntitlementState['validityPreset']) => {
    setEntitlement((old) => ({ ...old, validityPreset: value, validUntil: resolveValidUntil(value) }))
  }

  const canGoNext = currentKey !== 'machine' || canUseMachineCode
  const canSubmit = currentKey === 'confirm' && Boolean(selectedCustomer && selectedInstance && canUseMachineCode)

  return (
    <div className="license-issue-page">
      {messageContextHolder}
      <Alert
        className="operation-small-screen-warning"
        message={t('responsive.operationWarning')}
        showIcon
        type="warning"
      />
      <div className="license-mode-switch">
        <Segmented
          options={[
            { label: '在线签发', value: 'online' },
            { label: '离线签发', value: 'offline' },
          ]}
          value={mode}
          onChange={(value) => handleModeChange(value as IssueMode)}
        />
        <Tag color="blue">Ed25519</Tag>
        <Typography.Text type="secondary">私钥仅在服务端使用，不下发、不展示</Typography.Text>
      </div>

      <div className="ops-grid">
        <section className="ops-panel ops-span-7">
          <div className="ops-panel-header">
            <strong>{mode === 'offline' ? '签发 License（离线模式）' : '签发 License（在线模式）'}</strong>
            <SignatureBadge
              signed={Boolean(issueResult?.signed)}
              algorithm={issueResult?.signatureAlgorithm ?? 'Ed25519'}
            />
          </div>
          <div className="ops-panel-body license-wizard-main">
            <Steps current={currentStep} items={steps.map((item) => ({ title: item.title }))} />
            <Divider />
            {currentKey === 'target' && (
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
                      setSelectedInstanceId(undefined)
                    }}
                  />
                </Form.Item>
                <Form.Item label="客户" required>
                  <Select
                    loading={customersQuery.isLoading}
                    options={customers.map((item: CustomerRecord) => ({
                      label: `${item.name} / ${item.parentCustomerName ?? '直销'}`,
                      value: item.id,
                    }))}
                    value={selectedCustomer?.id}
                    onChange={(value) => {
                      setSelectedCustomerId(value)
                      setSelectedInstanceId(undefined)
                    }}
                  />
                </Form.Item>
                <Form.Item label="实例" required>
                  <Select
                    loading={instancesQuery.isLoading}
                    options={instances.map((item: InstanceRecord) => ({ label: item.name, value: item.id }))}
                    value={selectedInstance?.id}
                    onChange={setSelectedInstanceId}
                  />
                </Form.Item>
                {selectedInstance?.fingerprintHash && (
                  <Alert
                    message="已登记机器指纹"
                    description={<span className="fingerprint-text">{selectedInstance.fingerprintHash}</span>}
                    showIcon
                    type="success"
                  />
                )}
              </Form>
            )}

            {currentKey === 'machine' && (
              <div aria-busy={parseMachineCodeMutation.isPending} className="license-upload-section">
                <label className="license-file-picker">
                  <UploadCloud size={18} />
                  <span>上传机器码文件</span>
                  <input
                    aria-label="上传机器码文件"
                    type="file"
                    accept=".mfcode,.json"
                    onChange={(event) => void handleMachineCodeFile(event.target.files?.[0])}
                  />
                </label>
                {parseMachineCodeMutation.isPending && <Alert message="机器码解析中" showIcon type="info" />}
                {machineCode && (
                  <MachineCodeVerifyCard
                    fileName={machineCodeFileName}
                    parse={machineCode}
                    verdict={canUseMachineCode ? machineCode.verdict : 'instance_mismatch'}
                    selectedInstanceId={selectedInstance?.id}
                  />
                )}
              </div>
            )}

            {currentKey === 'entitlement' && (
              <Form layout="vertical">
                <Form.Item label="授权类型" required>
                  <Select
                    options={editionOptions}
                    value={entitlement.edition}
                    onChange={(value) => setEntitlement((old) => ({ ...old, edition: value }))}
                  />
                </Form.Item>
                <Form.Item label="有效期" required>
                  <Space.Compact block>
                    <Select
                      options={validityPresetOptions}
                      value={entitlement.validityPreset}
                      onChange={handleValidityPresetChange}
                    />
                    <Input
                      aria-label="到期日"
                      value={entitlement.validUntil}
                      onChange={(event) =>
                        setEntitlement((old) => ({ ...old, validityPreset: 'custom', validUntil: event.target.value }))
                      }
                    />
                  </Space.Compact>
                </Form.Item>
                <Form.Item label="用户上限" required>
                  <InputNumber
                    min={1}
                    value={entitlement.maxUsers}
                    onChange={(value) => setEntitlement((old) => ({ ...old, maxUsers: value ?? 1 }))}
                  />
                </Form.Item>
                <Form.Item label="授权功能" required>
                  <Checkbox.Group
                    options={featureOptions}
                    value={entitlement.features}
                    onChange={(values) => setEntitlement((old) => ({ ...old, features: values as FeatureFlag[] }))}
                  />
                </Form.Item>
                <Form.Item label="是否需在线租约" required>
                  <Radio.Group
                    disabled={mode === 'offline'}
                    value={leaseRequired}
                    onChange={(event) => setEntitlement((old) => ({ ...old, leaseRequired: event.target.value }))}
                  >
                    <Radio value>是</Radio>
                    <Radio value={false}>否</Radio>
                  </Radio.Group>
                </Form.Item>
                {mode === 'offline' && (
                  <Alert message="离线模式过期后直接进入受限模式，无宽限降级" showIcon type="warning" />
                )}
              </Form>
            )}

            {currentKey === 'degradation' && (
              <Form layout="vertical">
                <Form.Item label="临近到期提醒">
                  <InputNumber
                    addonAfter="天"
                    min={1}
                    value={degradation.expiringSoonDays}
                    onChange={(value) => setDegradation((old) => ({ ...old, expiringSoonDays: value ?? 15 }))}
                  />
                </Form.Item>
                <Form.Item label="续租周期">
                  <InputNumber
                    addonAfter="小时"
                    disabled={!leaseRequired}
                    min={1}
                    value={degradation.leaseIntervalHours}
                    onChange={(value) => setDegradation((old) => ({ ...old, leaseIntervalHours: value ?? 168 }))}
                  />
                </Form.Item>
                <Form.Item label="宽限期时长">
                  <InputNumber
                    addonAfter="小时"
                    disabled={!leaseRequired}
                    min={0}
                    value={degradation.gracePeriodHours}
                    onChange={(value) => setDegradation((old) => ({ ...old, gracePeriodHours: value ?? 336 }))}
                  />
                </Form.Item>
                <Form.Item label="宽限期并发上限">
                  <InputNumber
                    disabled={!leaseRequired}
                    min={0}
                    value={degradation.graceMaxConcurrency}
                    onChange={(value) => setDegradation((old) => ({ ...old, graceMaxConcurrency: value ?? 1 }))}
                  />
                </Form.Item>
                <Form.Item label="宽限期每日篇数">
                  <InputNumber
                    disabled={!leaseRequired}
                    min={0}
                    value={degradation.graceDailyTranslationLimit}
                    onChange={(value) => setDegradation((old) => ({ ...old, graceDailyTranslationLimit: value ?? 5 }))}
                  />
                </Form.Item>
                <Form.Item label="宽限结束后受限">
                  <Radio.Group
                    value={degradation.restrictedOnGraceEnd}
                    onChange={(event) =>
                      setDegradation((old) => ({ ...old, restrictedOnGraceEnd: event.target.value }))
                    }
                  >
                    <Radio value>是</Radio>
                    <Radio value={false}>否</Radio>
                  </Radio.Group>
                </Form.Item>
              </Form>
            )}

            {currentKey === 'confirm' && (
              <div className="license-confirm">
                <Alert
                  message="确认即签发"
                  description="提交后将调用服务端 SigningService 生成签名 License，并写入审计日志。"
                  showIcon
                  type="info"
                />
                <Descriptions
                  column={1}
                  items={[
                    { key: 'mode', label: '签发模式', children: mode === 'offline' ? '离线签发' : '在线签发' },
                    { key: 'product', label: '产品', children: selectedProduct?.name ?? '-' },
                    { key: 'customer', label: '客户', children: selectedCustomer?.name ?? '-' },
                    { key: 'instance', label: '实例', children: selectedInstance?.name ?? '-' },
                    {
                      key: 'edition',
                      label: '授权类型',
                      children: editionOptions.find((item) => item.value === entitlement.edition)?.label,
                    },
                    {
                      key: 'validity',
                      label: '有效期',
                      children: `${entitlement.validFrom} ~ ${entitlement.validUntil}`,
                    },
                    { key: 'users', label: '用户上限', children: entitlement.maxUsers },
                    { key: 'features', label: '功能清单', children: entitlement.features.join(', ') },
                    { key: 'lease', label: '在线租约', children: leaseRequired ? '需要' : '不需要' },
                    {
                      key: 'degradation',
                      label: '降级策略',
                      children: `${mode} / 提前 ${degradation.expiringSoonDays} 天提醒`,
                    },
                    {
                      key: 'machine',
                      label: '机器绑定',
                      children: (
                        <span className="fingerprint-text">
                          {(machineCode?.fingerprintHash ?? selectedInstance?.fingerprintHash ?? '').slice(0, 32)}
                        </span>
                      ),
                    },
                    {
                      key: 'schema',
                      label: '指纹 schema',
                      children: machineCode?.fingerprintSchemaVersion ?? 'mc-fp-v1',
                    },
                    { key: 'signature', label: '签名算法', children: 'Ed25519' },
                  ]}
                  size="small"
                />
              </div>
            )}

            <div className="license-wizard-actions">
              <Button disabled={currentStep === 0} onClick={() => setCurrentStep((old) => Math.max(0, old - 1))}>
                上一步
              </Button>
              {currentKey !== 'confirm' ? (
                <Button type="primary" disabled={!canGoNext} onClick={() => setCurrentStep((old) => old + 1)}>
                  下一步
                </Button>
              ) : (
                <Button
                  icon={mode === 'offline' ? <Download size={16} /> : <ShieldCheck size={16} />}
                  type="primary"
                  loading={issueMutation.isPending}
                  disabled={!canSubmit}
                  onClick={() => issueMutation.mutate()}
                >
                  {mode === 'offline' ? '签发并下载 License' : '签发并激活'}
                </Button>
              )}
            </div>
          </div>
        </section>

        <section className="ops-panel ops-span-5">
          <div className="ops-panel-header">
            <strong>即将签发</strong>
            <Tag color={mode === 'offline' ? 'orange' : 'green'}>{mode === 'offline' ? '离线' : '在线'}</Tag>
          </div>
          <div className="ops-panel-body license-summary">
            <Descriptions
              column={1}
              items={[
                { key: 'result', label: '结果', children: buildIssueResultText(mode, issueResult) },
                { key: 'product', label: '产品', children: selectedProduct?.name ?? '-' },
                { key: 'customer', label: '客户', children: selectedCustomer?.name ?? '-' },
                { key: 'instance', label: '实例', children: selectedInstance?.name ?? '-' },
                {
                  key: 'edition',
                  label: '授权类型',
                  children: editionOptions.find((item) => item.value === entitlement.edition)?.label,
                },
                { key: 'validity', label: '有效期', children: `${entitlement.validFrom} ~ ${entitlement.validUntil}` },
                { key: 'users', label: '用户上限', children: entitlement.maxUsers },
                { key: 'features', label: '功能', children: entitlement.features.join(' / ') },
                {
                  key: 'fingerprint',
                  label: '机器绑定',
                  children: (
                    <span className="fingerprint-text">
                      {(machineCode?.fingerprintHash ?? selectedInstance?.fingerprintHash ?? '').slice(0, 16)}
                    </span>
                  ),
                },
                {
                  key: 'signature',
                  label: '签名',
                  children: <SignatureBadge signed={Boolean(issueResult?.signed)} algorithm="Ed25519" />,
                },
              ]}
              size="small"
            />
            {issueResult && (
              <div className="license-result-actions">
                <Typography.Text code>{issueResult.licenseId}</Typography.Text>
                {mode === 'offline' && (
                  <Button
                    icon={<FileKey2 size={16} />}
                    loading={downloadMutation.isPending}
                    type="primary"
                    onClick={() => downloadMutation.mutate(issueResult.licenseId)}
                  >
                    下载 License 文件
                  </Button>
                )}
                <Button>
                  <Link to={`/audits?auditId=${issueResult.auditId}`}>查看审计</Link>
                </Button>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
