import { HttpResponse, http } from 'msw'

import { audits, customers, health, instances, licenses, products, versions } from '@/mocks/data/resources'
import type {
  AdminErrorResponse,
  AdminPage,
  AdminResponse,
  AuditDTO,
  CustomerDTO,
  InstanceDTO,
  LicenseDTO,
  ProductDTO,
  VersionDTO,
} from '@/shared/types/api'
import { auditActions, type AuditAction, type AuditEntry } from '@/shared/types/audit'
import type { CustomerRecord, InstanceDetailData, InstanceRecord } from '@/shared/types/customer'
import type { Edition, FeatureFlag, InstanceCredentialStatus, LicenseState, VersionState } from '@/shared/types/enums'
import type { IssueLicenseForm, LicenseRecord } from '@/shared/types/license'
import type { PackageSignResultDTO, VersionCompatRange, VersionRecord } from '@/shared/types/version'
import { logInfo } from '@/shared/utils/logger'

const mockAdminBase = '*/admin/api/v1'
const serverNow = health.serverTime

let customerRows = [...customers]
let productRows = [...products]
let instanceRows = [...instances]
let licenseRows = [...licenses]
let versionRows = [...versions]
let auditRows = [...audits]

const credentialStateByInstance = new Map<string, InstanceCredentialStatus>([
  ['inst_cmb_prod', 'active'],
  ['inst_htsc_test', 'grace'],
  ['inst_demo_trial', 'revoked'],
])

const tokenSuffixByInstance = new Map<string, string>([
  ['inst_cmb_prod', '3a2f'],
  ['inst_htsc_test', '9c7d'],
  ['inst_demo_trial', '0000'],
])

/** 生成 Mock 请求追踪 ID。 */
function requestId(request: Request): string {
  return request.headers.get('X-Request-ID') ?? `mock_${crypto.randomUUID()}`
}

/** 返回 P9 管理面成功包络。 */
function adminOk<TData>(request: Request, data: TData, message = 'ok') {
  const body: AdminResponse<TData> = {
    success: true,
    data,
    message,
    requestId: requestId(request),
  }
  return HttpResponse.json(body)
}

/** 返回 P9 管理面错误包络。 */
function adminError(request: Request, status: number, errorCode: string, errorMessage: string) {
  const body: AdminErrorResponse = {
    success: false,
    errorCode,
    errorMessage,
    message: errorMessage,
    requestId: requestId(request),
  }
  return HttpResponse.json(body, { status })
}

/** 返回 P9 管理面分页包络。 */
function page<TItem>(items: TItem[], pageNumber = 1, pageSize = 20): AdminPage<TItem> {
  const start = (pageNumber - 1) * pageSize
  return {
    items: items.slice(start, start + pageSize),
    total: items.length,
    page: pageNumber,
    pageSize,
  }
}

/** 从请求 URL 中读取分页参数。 */
function readPageParams(request: Request): { pageNumber: number; pageSize: number } {
  const url = new URL(request.url)
  const limit = Number(url.searchParams.get('limit'))
  const offset = Number(url.searchParams.get('offset'))
  const pageSize = Number(url.searchParams.get('pageSize') ?? (Number.isFinite(limit) && limit > 0 ? limit : 20))
  const pageNumber = Number(
    url.searchParams.get('page') ??
      (Number.isFinite(offset) && offset >= 0 && Number.isFinite(pageSize) && pageSize > 0
        ? Math.floor(offset / pageSize) + 1
        : 1),
  )
  return {
    pageNumber: Number.isFinite(pageNumber) && pageNumber > 0 ? pageNumber : 1,
    pageSize: Number.isFinite(pageSize) && pageSize > 0 ? pageSize : 20,
  }
}

/** 读取 JSON 请求体，空体或非 JSON 时返回空对象。 */
async function readJsonBody<TBody>(request: Request): Promise<Partial<TBody>> {
  try {
    return (await request.json()) as Partial<TBody>
  } catch {
    return {}
  }
}

/** 按服务端可信时间计算剩余天数。 */
function daysRemaining(expiresAt?: string): number {
  if (!expiresAt) {
    return 0
  }
  const diffMs = new Date(expiresAt).getTime() - new Date(serverNow).getTime()
  return Math.ceil(diffMs / (24 * 60 * 60 * 1000))
}

/** 将早期徽章状态映射为 P11/P12 LicenseState。 */
function mapLicenseState(state?: LicenseDTO['state']): LicenseState {
  if (state === 'not_activated') {
    return 'inactive'
  }
  if (state === 'lease_grace') {
    return 'leased'
  }
  if (state === 'restricted') {
    return 'inactive'
  }
  return state ?? 'inactive'
}

/** 将 mock 版本状态映射为 P11/P12 VersionState。 */
function mapVersionState(state: VersionDTO['state']): VersionState {
  if (state === 'published') {
    return 'published'
  }
  if (state === 'archived') {
    return 'archived'
  }
  if (state === 'ready') {
    return 'ready'
  }
  return 'draft'
}

/** 根据授权版本返回默认功能开关。 */
function featuresByEdition(edition: Edition): FeatureFlag[] {
  if (edition === 'enterprise') {
    return ['advanced_model', 'batch_translation', 'termbase_export', 'custom_prompt']
  }
  if (edition === 'standard') {
    return ['batch_translation', 'custom_prompt']
  }
  return ['custom_prompt']
}

/** 根据 ID 查找产品主数据。 */
function findProduct(productId?: string): ProductDTO {
  return productRows.find((item) => item.id === productId) ?? productRows[0]
}

/** 根据最终客户的父级关系查找渠道或销售归属。 */
function findOwnerCustomer(customer?: CustomerDTO): CustomerDTO | undefined {
  return customer?.parentCustomerId ? customerRows.find((item) => item.id === customer.parentCustomerId) : undefined
}

/** 归一化客户父级展示名，避免编辑角色后列表仍显示旧归属。 */
function normalizeCustomerParent<TCustomer extends Partial<CustomerDTO>>(customer: TCustomer): TCustomer {
  if (customer.customerType !== 'end_customer') {
    return { ...customer, parentCustomerId: undefined, parentCustomerName: undefined }
  }
  const parent = customer.parentCustomerId
    ? customerRows.find((item) => item.id === customer.parentCustomerId)
    : undefined
  return { ...customer, parentCustomerName: parent?.name }
}

/** 生成客户记录，并按当前实例表实时计算实例数量。 */
function toCustomerRecord(item: CustomerDTO): CustomerRecord {
  const productIds = new Set(
    instanceRows.filter((instance) => instance.customerId === item.id).map((instance) => instance.productId),
  )
  const parent = item.parentCustomerId
    ? customerRows.find((customer) => customer.id === item.parentCustomerId)
    : undefined
  return {
    ...item,
    customerType: item.customerType ?? 'end_customer',
    parentCustomerName: item.parentCustomerName ?? parent?.name,
    instanceCount: instanceRows.filter((instance) => instance.customerId === item.id).length,
    productCount: item.productCount ?? productIds.size,
  }
}

/** 查找实例当前绑定的 License DTO。 */
function findLicenseByInstance(instance: InstanceDTO): LicenseDTO | undefined {
  return licenseRows.find(
    (license) =>
      license.id === instance.license?.id ||
      license.instanceId === instance.id ||
      (license.customerName === instance.customerName && license.instanceName === instance.name),
  )
}

/** 按 License DTO 反查实例。 */
function findInstanceByLicense(license: LicenseDTO): InstanceDTO | undefined {
  return instanceRows.find(
    (instance) =>
      instance.id === license.instanceId ||
      instance.license?.id === license.id ||
      (instance.customerName === license.customerName && instance.name === license.instanceName),
  )
}

/** 构造实例凭据摘要，前端只接收脱敏 token。 */
function buildCredential(instance: InstanceDTO): InstanceRecord['credential'] {
  const status = credentialStateByInstance.get(instance.id) ?? (instance.status === 'disabled' ? 'revoked' : 'missing')
  const suffix = tokenSuffixByInstance.get(instance.id) ?? '7f6e'
  return {
    status,
    instanceToken:
      status === 'missing'
        ? undefined
        : {
            maskedValue: `inst_live_••••••${suffix}`,
            visibleSuffix: suffix,
            copyable: false,
            issuedAt: '2026-06-11T02:10:00Z',
            expiresAt: '2026-06-12T02:30:00Z',
          },
    issuedAt: status === 'missing' ? undefined : '2026-06-11T02:10:00Z',
    expiresAt: status === 'missing' ? undefined : '2026-06-12T02:30:00Z',
    lastRotatedAt: status === 'missing' ? undefined : '2026-06-11T02:10:00Z',
  }
}

/** 将实例 DTO 转换为 P12 实例列表记录。 */
function toInstanceRecord(item: InstanceDTO): InstanceRecord {
  const license = findLicenseByInstance(item)
  const customer = customerRows.find((row) => row.id === item.customerId)
  const owner = findOwnerCustomer(customer)
  const product = findProduct(item.productId)
  return {
    id: item.id,
    customerId: item.customerId,
    customerName: item.customerName,
    customerType: item.customerType ?? customer?.customerType,
    ownerCustomerId: item.ownerCustomerId ?? owner?.id,
    ownerCustomerName: item.ownerCustomerName ?? owner?.name,
    productId: product.id,
    productCode: product.code,
    productName: product.name,
    name: item.name,
    environment: item.environment,
    contact: item.contact,
    note: item.note,
    status: item.status,
    currentVersion: item.currentVersion,
    lastHeartbeatAt: item.lastHeartbeatAt,
    fingerprintHash: item.machineFingerprintHash,
    fingerprintSchemaVersion: 'mc-fp-v1',
    license: license
      ? {
          licenseId: license.id,
          state: mapLicenseState(license.state),
          edition: license.edition,
          validUntil: license.expiresAt,
          daysRemaining: daysRemaining(license.expiresAt),
          leaseExpiresAt: '2026-06-12T02:30:00Z',
        }
      : undefined,
    credential: buildCredential(item),
  }
}

/** 构造实例详情中的 License 明细。 */
function toCurrentLicenseDetail(instance: InstanceDTO): InstanceDetailData['currentLicense'] {
  const license = findLicenseByInstance(instance)
  if (!license) {
    return null
  }
  return {
    licenseId: license.id,
    state: mapLicenseState(license.state),
    edition: license.edition,
    issuedAt: license.id.startsWith('lic_2026') ? serverNow : '2026-06-11T02:20:00Z',
    expiresAt: license.expiresAt,
    daysRemaining: daysRemaining(license.expiresAt),
    maxUsers: license.edition === 'enterprise' ? 100 : license.edition === 'standard' ? 30 : 5,
    features: featuresByEdition(license.edition),
    signatureAlgorithm: 'Ed25519',
  }
}

/** 将实例 DTO 转换为 P12 实例详情数据。 */
function toInstanceDetail(item: InstanceDTO): InstanceDetailData {
  const record = toInstanceRecord(item)
  const credential = buildCredential(item)
  const leaseStatus =
    credential.status === 'revoked' || item.status === 'disabled'
      ? 'revoked'
      : item.lastHeartbeatAt && daysRemaining('2026-06-12T02:30:00Z') >= 0
        ? 'normal'
        : 'abnormal'

  return {
    ...record,
    credential,
    auditRequestId: `req_${item.id}`,
    leaseVersion: item.id === 'inst_cmb_prod' ? 7 : 2,
    trustedServerTime: serverNow,
    currentLicense: toCurrentLicenseDetail(item),
    machineBinding: {
      fingerprintDigest: item.machineFingerprintHash ?? '',
      fingerprintSchemaVersion: 'mc-fp-v1',
      tolerancePolicy: 'CPU/主板/磁盘三因子至少两项一致',
      lastVerifiedAt: item.lastHeartbeatAt ?? null,
      lastVerifyResult: item.machineFingerprintHash ? 'pass' : null,
      machineCodeImportedAt: '2026-06-11T02:05:00Z',
      fingerprintDrift: false,
    },
    runtime: {
      currentVersion: item.currentVersion ?? '-',
      lastHeartbeatAt: item.lastHeartbeatAt ?? null,
      leaseVersion: item.id === 'inst_cmb_prod' ? 7 : 2,
      lastLeaseAt: item.status === 'active' ? '2026-06-11T02:26:00Z' : null,
      leaseStatus,
    },
  }
}

/** 将 License DTO 转换为 P11/P13 LicenseRecord。 */
function toLicenseRecord(item: LicenseDTO): LicenseRecord {
  const instance = findInstanceByLicense(item)
  const customer = customerRows.find((row) => row.id === item.customerId || row.name === item.customerName)
  const owner = item.ownerCustomerId
    ? customerRows.find((row) => row.id === item.ownerCustomerId)
    : findOwnerCustomer(customer)
  const product = findProduct(item.productId ?? instance?.productId)
  return {
    licenseId: item.id,
    customerId: customer?.id ?? item.customerId ?? instance?.customerId ?? 'cust_unknown',
    customerName: item.customerName,
    ownerCustomerId: owner?.id,
    ownerCustomerName: item.ownerCustomerName ?? owner?.name,
    customerProductBindingId: item.customerProductBindingId,
    productId: product.id,
    productCode: product.code,
    productName: product.name,
    instanceId: item.instanceId ?? instance?.id ?? 'inst_unknown',
    instanceName: item.instanceName,
    edition: item.edition,
    issuedAt: item.id.startsWith('lic_2026') ? serverNow : '2026-06-11T02:20:00Z',
    expiresAt: item.expiresAt,
    maxUsers: item.edition === 'enterprise' ? 100 : item.edition === 'standard' ? 30 : 5,
    features: featuresByEdition(item.edition),
    machineFingerprintHash: instance?.machineFingerprintHash ?? '',
    leaseRequired: true,
    signatureAlgorithm: 'Ed25519',
    state: mapLicenseState(item.state),
    daysRemaining: daysRemaining(item.expiresAt),
  }
}

/** 将 mock 审计动作归一为前端审计动作枚举。 */
function normalizeAuditAction(action: string): AuditAction {
  return auditActions.includes(action as AuditAction) ? (action as AuditAction) : 'update.download_grant'
}

/** 将 AuditDTO 转换为 P11/P12 AuditEntry。 */
function toAuditEntry(item: AuditDTO): AuditEntry {
  return {
    id: item.id,
    requestId: item.requestId ?? `req_${item.id}`,
    occurredAt: item.createdAt,
    operator: item.actor,
    action: normalizeAuditAction(item.actionType),
    customerId: item.customer?.id,
    customerName: item.customer?.name,
    instanceId: item.instance?.id,
    instanceName: item.instance?.name,
    licenseId: item.licenseId,
    versionId: item.versionId,
    version: item.version,
    result: item.result === 'success' ? 'success' : 'failure',
    ip: item.ip,
    paramsDigest: item.paramsDigest,
    durationMs: item.durationMs,
    failureReason: item.failReason,
  }
}

/** 构造版本兼容范围，mock 默认兼容当前主版本。 */
function defaultCompatRange(version: string): VersionCompatRange {
  const major = version.match(/^v?(\d+)/)?.[1] ?? '2'
  return { min: `v${major}.0.0`, max: `v${major}.x` }
}

/** 将 VersionDTO 转换为 P11/P13 VersionRecord。 */
function toVersionRecord(item: VersionDTO): VersionRecord {
  const product = findProduct(item.productId)
  return {
    versionId: item.id,
    productId: product.id,
    productCode: product.code,
    productName: product.name,
    version: item.version,
    releaseSequence: item.releaseSequence,
    release_sequence: item.releaseSequence,
    releaseDate: item.state === 'published' ? '2026-06-11T01:45:00Z' : '',
    releaseNotes: `${item.version} ${item.channel} 发布说明`,
    channel: item.channel,
    compatRange: defaultCompatRange(item.version),
    rollbackAllowed: item.rollbackAllowed,
    rollback_allowed: item.rollbackAllowed,
    requiresEntitlement: item.channel === 'stable',
    state: mapVersionState(item.state),
    package: item.checksumSha256
      ? {
          packageId: `pkg_${item.id}`,
          fileName: `MerqFin-${item.version}-${item.platform}.zip`,
          sizeBytes: 1024 * 1024 * 42,
          sha256: item.checksumSha256,
          signature: 'mock-ed25519-signature',
          dbMigration: { present: true, fromSchema: 2, toSchema: 3, reversible: false, scriptCount: 1 },
          uploadedBy: 'ops_admin',
          uploadedAt: '2026-06-11T01:30:00Z',
        }
      : undefined,
  }
}

/** 写入一条可追溯审计记录。 */
function appendAudit(actionType: AuditAction, result: AuditDTO['result'], partial: Partial<AuditDTO>) {
  auditRows = [
    {
      id: `audit_${crypto.randomUUID().slice(0, 8)}`,
      actor: 'ops_admin',
      actionType,
      result,
      ip: '127.0.0.1',
      createdAt: serverNow,
      ...partial,
    },
    ...auditRows,
  ]
}

export const handlers = [
  http.post(`${mockAdminBase}/auth/login`, async ({ request }) => {
    const body = await readJsonBody<{ username: string; password: string }>(request)
    const username = body.username || 'ops_admin'
    logInfo('mock_auth_login', { intent: 'MSW 返回单管理员登录会话', username })
    if (body.password === 'locked') {
      return adminError(request, 429, 'OPS-0429', '连续失败次数过多，请稍后再试')
    }
    if (username !== 'ops_admin' || body.password === 'wrong') {
      return adminError(request, 401, 'OPS-0401', '账号或密码错误，连续失败将触发限流')
    }
    appendAudit('auth.login', 'success', { paramsDigest: '单管理员登录成功' })
    return adminOk(request, {
      username,
      sessionToken: `mock_session_${crypto.randomUUID()}`,
      expiresAt: '2026-06-11T10:30:00Z',
      expiresIn: 28800,
    })
  }),

  http.get(`${mockAdminBase}/auth/me`, ({ request }) =>
    adminOk(request, { username: 'ops_admin', expiresAt: '2026-06-11T10:30:00Z', expiresIn: 28800 }),
  ),

  http.post(`${mockAdminBase}/auth/logout`, ({ request }) => {
    logInfo('mock_auth_logout', { intent: 'MSW 清理单管理员会话' })
    appendAudit('auth.logout', 'success', { paramsDigest: '单管理员登出' })
    return adminOk(request, { loggedOut: true })
  }),

  http.put(`${mockAdminBase}/auth/password`, async ({ request }) => {
    const body = await readJsonBody<{ oldPassword: string }>(request)
    if (body.oldPassword === 'wrong') {
      return adminError(request, 400, 'OPS-0401', '原密码不正确')
    }
    return adminOk(request, { changed: true })
  }),

  http.post(`${mockAdminBase}/auth/change-password`, ({ request }) => adminOk(request, { changed: true })),

  http.get(`${mockAdminBase}/products`, ({ request }) => {
    const url = new URL(request.url)
    const keyword = url.searchParams.get('keyword')?.trim()
    const status = url.searchParams.get('status')
    const { pageNumber, pageSize } = readPageParams(request)
    const rows = productRows.filter(
      (item) =>
        (!keyword || item.name.includes(keyword) || item.code.includes(keyword)) && (!status || item.status === status),
    )
    return adminOk(request, page(rows, pageNumber, pageSize))
  }),

  http.post(`${mockAdminBase}/products`, async ({ request }) => {
    const body = await readJsonBody<ProductDTO>(request)
    const product: ProductDTO = {
      id: `prod_${crypto.randomUUID().slice(0, 8)}`,
      code: body.code ?? 'new-product',
      name: body.name ?? '新产品',
      description: body.description,
      status: 'active',
      createdAt: serverNow,
      updatedAt: serverNow,
    }
    productRows = [product, ...productRows]
    appendAudit('version.create', 'success', { paramsDigest: `创建产品 ${product.code}` })
    return adminOk(request, product, 'created')
  }),

  http.patch(`${mockAdminBase}/products/:id`, async ({ params, request }) => {
    const id = String(params.id)
    const body = await readJsonBody<ProductDTO>(request)
    productRows = productRows.map((item) => (item.id === id ? { ...item, ...body, updatedAt: serverNow } : item))
    return adminOk(request, productRows.find((item) => item.id === id) ?? productRows[0])
  }),

  http.put(`${mockAdminBase}/products/:id`, async ({ params, request }) => {
    const id = String(params.id)
    const body = await readJsonBody<ProductDTO>(request)
    productRows = productRows.map((item) => (item.id === id ? { ...item, ...body, updatedAt: serverNow } : item))
    return adminOk(request, productRows.find((item) => item.id === id) ?? productRows[0])
  }),

  http.post(`${mockAdminBase}/products/:id/disable`, ({ params, request }) => {
    const id = String(params.id)
    productRows = productRows.map((item) =>
      item.id === id ? { ...item, status: 'disabled', updatedAt: serverNow } : item,
    )
    return adminOk(request, productRows.find((item) => item.id === id) ?? productRows[0])
  }),

  http.post(`${mockAdminBase}/products/:id/enable`, ({ params, request }) => {
    const id = String(params.id)
    productRows = productRows.map((item) =>
      item.id === id ? { ...item, status: 'active', updatedAt: serverNow } : item,
    )
    return adminOk(request, productRows.find((item) => item.id === id) ?? productRows[0])
  }),

  http.get(`${mockAdminBase}/customers`, ({ request }) => {
    const url = new URL(request.url)
    const keyword = url.searchParams.get('keyword')?.trim()
    const status = url.searchParams.get('status')
    const customerType = url.searchParams.get('customer_type') ?? url.searchParams.get('customerType')
    const parentCustomerId = url.searchParams.get('parent_customer_id') ?? url.searchParams.get('parentCustomerId')
    const { pageNumber, pageSize } = readPageParams(request)
    const rows = customerRows
      .map(toCustomerRecord)
      .filter(
        (item) =>
          (!keyword ||
            item.name.includes(keyword) ||
            item.contact?.includes(keyword) ||
            item.parentCustomerName?.includes(keyword)) &&
          (!status || item.status === status) &&
          (!customerType || item.customerType === customerType) &&
          (!parentCustomerId || item.parentCustomerId === parentCustomerId),
      )
    return adminOk(request, page(rows, pageNumber, pageSize))
  }),

  http.post(`${mockAdminBase}/customers`, async ({ request }) => {
    const body = await readJsonBody<CustomerDTO>(request)
    const customer: CustomerDTO = normalizeCustomerParent({
      id: `cust_${crypto.randomUUID().slice(0, 8)}`,
      name: body.name ?? '新客户',
      customerType: body.customerType ?? 'end_customer',
      parentCustomerId: body.customerType === 'end_customer' ? body.parentCustomerId : undefined,
      contact: body.contact,
      note: body.note,
      status: 'active',
      instanceCount: 0,
      productCount: 0,
      createdAt: serverNow,
    })
    customerRows = [customer, ...customerRows]
    appendAudit('customer.create', 'success', {
      customer: { id: customer.id, name: customer.name },
      paramsDigest: '创建客户',
    })
    return adminOk(request, toCustomerRecord(customer), 'created')
  }),

  http.patch(`${mockAdminBase}/customers/:id`, async ({ params, request }) => {
    const id = String(params.id)
    const body = await readJsonBody<CustomerDTO>(request)
    customerRows = customerRows.map((item) => (item.id === id ? normalizeCustomerParent({ ...item, ...body }) : item))
    return adminOk(request, toCustomerRecord(customerRows.find((item) => item.id === id) ?? customerRows[0]))
  }),

  http.put(`${mockAdminBase}/customers/:id`, async ({ params, request }) => {
    const id = String(params.id)
    const body = await readJsonBody<CustomerDTO>(request)
    customerRows = customerRows.map((item) => (item.id === id ? normalizeCustomerParent({ ...item, ...body }) : item))
    return adminOk(request, toCustomerRecord(customerRows.find((item) => item.id === id) ?? customerRows[0]))
  }),

  http.post(`${mockAdminBase}/customers/:id/disable`, ({ params, request }) => {
    const id = String(params.id)
    customerRows = customerRows.map((item) => (item.id === id ? { ...item, status: 'disabled' } : item))
    instanceRows = instanceRows.map((item) => (item.customerId === id ? { ...item, status: 'disabled' } : item))
    const customer = customerRows.find((item) => item.id === id) ?? customerRows[0]
    appendAudit('customer.disable', 'success', {
      customer: { id: customer.id, name: customer.name },
      paramsDigest: '停用客户，关联实例拒绝激活与续租',
    })
    return adminOk(request, toCustomerRecord(customer))
  }),

  http.post(`${mockAdminBase}/customers/:id/enable`, ({ params, request }) => {
    const id = String(params.id)
    customerRows = customerRows.map((item) => (item.id === id ? { ...item, status: 'active' } : item))
    return adminOk(request, toCustomerRecord(customerRows.find((item) => item.id === id) ?? customerRows[0]))
  }),

  http.get(`${mockAdminBase}/instances`, ({ request }) => {
    const url = new URL(request.url)
    const customerId = url.searchParams.get('customer_id') ?? url.searchParams.get('customerId')
    const productId = url.searchParams.get('product_id') ?? url.searchParams.get('productId')
    const status = url.searchParams.get('status')
    const { pageNumber, pageSize } = readPageParams(request)
    const rows = instanceRows
      .filter(
        (item) =>
          (!customerId || item.customerId === customerId) &&
          (!productId || item.productId === productId) &&
          (!status || item.status === status),
      )
      .map(toInstanceRecord)
    return adminOk(request, page(rows, pageNumber, pageSize))
  }),

  http.post(`${mockAdminBase}/instances`, async ({ request }) => {
    const body = await readJsonBody<InstanceDTO>(request)
    const customer = customerRows.find((item) => item.id === body.customerId)
    const owner = findOwnerCustomer(customer)
    const product = findProduct(body.productId)
    const instance: InstanceDTO = {
      id: `inst_${crypto.randomUUID().slice(0, 8)}`,
      customerId: body.customerId ?? 'cust_unknown',
      customerName: customer?.name ?? '未知客户',
      customerType: customer?.customerType,
      ownerCustomerId: owner?.id,
      ownerCustomerName: owner?.name,
      productId: product.id,
      productCode: product.code,
      productName: product.name,
      name: body.name ?? '新实例',
      environment: body.environment ?? 'prod',
      contact: body.contact,
      note: body.note,
      status: customer?.status === 'disabled' ? 'disabled' : 'active',
      currentVersion: body.currentVersion ?? 'v2.0.1',
      machineFingerprintHash: 'e6f1c2a4e6f1c2a4e6f1c2a4e6f1c2a4e6f1c2a4e6f1c2a4e6f1c2a4e6f1c2a4',
    }
    instanceRows = [instance, ...instanceRows]
    credentialStateByInstance.set(instance.id, 'missing')
    appendAudit('instance.create', 'success', {
      customer: customer ? { id: customer.id, name: customer.name } : undefined,
      instance: { id: instance.id, name: instance.name },
      paramsDigest: '创建实例',
    })
    return adminOk(request, toInstanceRecord(instance), 'created')
  }),

  http.get(`${mockAdminBase}/instances/:id`, ({ params, request }) => {
    const id = String(params.id)
    return adminOk(request, toInstanceDetail(instanceRows.find((item) => item.id === id) ?? instanceRows[0]))
  }),

  http.patch(`${mockAdminBase}/instances/:id`, async ({ params, request }) => {
    const id = String(params.id)
    const body = await readJsonBody<InstanceDTO>(request)
    instanceRows = instanceRows.map((item) => (item.id === id ? { ...item, ...body } : item))
    return adminOk(request, toInstanceRecord(instanceRows.find((item) => item.id === id) ?? instanceRows[0]))
  }),

  http.put(`${mockAdminBase}/instances/:id`, async ({ params, request }) => {
    const id = String(params.id)
    const body = await readJsonBody<InstanceDTO>(request)
    instanceRows = instanceRows.map((item) => (item.id === id ? { ...item, ...body } : item))
    return adminOk(request, toInstanceRecord(instanceRows.find((item) => item.id === id) ?? instanceRows[0]))
  }),

  http.post(`${mockAdminBase}/instances/:id/disable`, ({ params, request }) => {
    const id = String(params.id)
    instanceRows = instanceRows.map((item) => (item.id === id ? { ...item, status: 'disabled' } : item))
    const instance = instanceRows.find((item) => item.id === id) ?? instanceRows[0]
    appendAudit('instance.disable', 'success', {
      customer: { id: instance.customerId, name: instance.customerName },
      instance: { id: instance.id, name: instance.name },
      paramsDigest: '停用实例',
    })
    return adminOk(request, toInstanceRecord(instance))
  }),

  http.post(`${mockAdminBase}/instances/:id/enable`, ({ params, request }) => {
    const id = String(params.id)
    instanceRows = instanceRows.map((item) => (item.id === id ? { ...item, status: 'active' } : item))
    return adminOk(request, toInstanceRecord(instanceRows.find((item) => item.id === id) ?? instanceRows[0]))
  }),

  http.post(`${mockAdminBase}/instances/:id/credentials/revoke`, ({ params, request }) => {
    const id = String(params.id)
    credentialStateByInstance.set(id, 'revoked')
    const instance = instanceRows.find((item) => item.id === id) ?? instanceRows[0]
    appendAudit('license.token_rotate', 'success', {
      customer: { id: instance.customerId, name: instance.customerName },
      instance: { id: instance.id, name: instance.name },
      paramsDigest: '吊销 instance_token',
    })
    return adminOk(request, toInstanceDetail(instance))
  }),

  http.post(`${mockAdminBase}/instances/:id/activation-quota/reset`, ({ params, request }) => {
    const id = String(params.id)
    credentialStateByInstance.set(id, 'active')
    tokenSuffixByInstance.set(id, '9b8c')
    const instance = instanceRows.find((item) => item.id === id) ?? instanceRows[0]
    appendAudit('license.token_reset', 'success', {
      customer: { id: instance.customerId, name: instance.customerName },
      instance: { id: instance.id, name: instance.name },
      paramsDigest: '重置实例激活配额',
    })
    return adminOk(request, toInstanceDetail(instance))
  }),

  http.post(`${mockAdminBase}/licenses/machine-code/parse`, ({ request }) =>
    adminOk(request, {
      verdict: 'valid',
      instanceId: 'inst_cmb_prod',
      fingerprintHash: 'a3f9c21d8e11b004a9f3c21d8e11b004a9f3c21d8e11b004a9f3c21d8e11b004',
      fingerprintSchemaVersion: 'mc-fp-v1',
      factorHashes: {
        cpu: 'a3f9c21d8e11b004',
        mac: 'f0e1d2c3b4a59687',
        board: '91a2b3c4d5e6f708',
        os: '7a6b5c4d3e2f1098',
      },
      factorCount: 4,
      platform: 'windows',
      privacyCheck: 'passed',
      generatedAt: '2026-06-11T02:20:00Z',
    }),
  ),

  http.get(`${mockAdminBase}/licenses`, ({ request }) => {
    const url = new URL(request.url)
    const state = url.searchParams.get('state')
    const customerId = url.searchParams.get('customer_id') ?? url.searchParams.get('customerId')
    const productId = url.searchParams.get('product_id') ?? url.searchParams.get('productId')
    const ownerCustomerId = url.searchParams.get('owner_customer_id') ?? url.searchParams.get('ownerCustomerId')
    const instanceId = url.searchParams.get('instance_id') ?? url.searchParams.get('instanceId')
    const { pageNumber, pageSize } = readPageParams(request)
    const rows = licenseRows
      .map(toLicenseRecord)
      .filter(
        (item) =>
          (!state || item.state === state) &&
          (!customerId || item.customerId === customerId) &&
          (!productId || item.productId === productId) &&
          (!ownerCustomerId || item.ownerCustomerId === ownerCustomerId) &&
          (!instanceId || item.instanceId === instanceId),
      )
    return adminOk(request, page(rows, pageNumber, pageSize))
  }),

  http.post(`${mockAdminBase}/licenses/issue`, async ({ request }) => {
    const body = await readJsonBody<IssueLicenseForm>(request)
    const instance = instanceRows.find((item) => item.id === body.instanceId)
    const customer = customerRows.find((item) => item.id === instance?.customerId)
    const owner = findOwnerCustomer(customer)
    const product = findProduct(body.productId ?? instance?.productId)
    const edition = body.edition ?? 'enterprise'
    const license: LicenseDTO = {
      id: `lic_2026_${crypto.randomUUID().slice(0, 8)}`,
      customerId: instance?.customerId,
      customerName: instance?.customerName ?? '未知客户',
      ownerCustomerId: owner?.id,
      ownerCustomerName: owner?.name,
      customerProductBindingId: instance ? `cpb_${instance.customerId}_${product.id}` : undefined,
      productId: product.id,
      productCode: product.code,
      productName: product.name,
      instanceId: instance?.id,
      instanceName: instance?.name ?? '未知实例',
      edition,
      state: 'valid',
      expiresAt: body.validUntil ?? '2026-12-31T00:00:00Z',
      keyId: 'ops-key-2026',
      signature: 'verified',
    }
    licenseRows = [license, ...licenseRows]
    if (instance) {
      instanceRows = instanceRows.map((item) =>
        item.id === instance.id
          ? { ...item, license: { id: license.id, state: 'valid', expiresAt: license.expiresAt } }
          : item,
      )
    }
    appendAudit('license.offline_issue', 'success', {
      customer: instance ? { id: instance.customerId, name: instance.customerName } : undefined,
      instance: instance ? { id: instance.id, name: instance.name } : undefined,
      paramsDigest: `签发 ${edition} License`,
    })
    return adminOk(request, {
      licenseId: license.id,
      signed: true,
      signatureAlgorithm: 'Ed25519',
      downloadUrl: `/admin/api/v1/licenses/${license.id}/download`,
      auditId: 'audit_issue',
    })
  }),

  http.post(`${mockAdminBase}/licenses/offline-issue`, async ({ request }) => {
    const body = await readJsonBody<IssueLicenseForm>(request)
    const instance = instanceRows.find((item) => item.id === body.instanceId) ?? instanceRows[0]
    const customer = customerRows.find((item) => item.id === instance.customerId)
    const owner = findOwnerCustomer(customer)
    const product = findProduct(instance.productId)
    const license: LicenseDTO = {
      id: `lic_offline_${crypto.randomUUID().slice(0, 8)}`,
      customerId: instance.customerId,
      customerName: instance.customerName,
      ownerCustomerId: owner?.id,
      ownerCustomerName: owner?.name,
      customerProductBindingId: `cpb_${instance.customerId}_${product.id}`,
      productId: product.id,
      productCode: product.code,
      productName: product.name,
      instanceId: instance.id,
      instanceName: instance.name,
      edition: body.edition ?? 'enterprise',
      state: 'valid',
      expiresAt: body.validUntil ?? '2026-12-31T00:00:00Z',
      keyId: 'ops-key-2026',
      signature: 'verified',
    }
    licenseRows = [license, ...licenseRows]
    appendAudit('license.issue', 'success', {
      customer: { id: instance.customerId, name: instance.customerName },
      instance: { id: instance.id, name: instance.name },
      paramsDigest: '离线签发 License',
    })
    return adminOk(request, {
      licenseId: license.id,
      signed: true,
      signatureAlgorithm: 'Ed25519',
      downloadUrl: `/admin/api/v1/licenses/${license.id}/download`,
      auditId: 'audit_offline',
    })
  }),

  http.post(`${mockAdminBase}/licenses/:id/revoke`, ({ params, request }) => {
    const id = String(params.id)
    licenseRows = licenseRows.map((item) => (item.id === id ? { ...item, state: 'revoked' } : item))
    instanceRows = instanceRows.map((item) =>
      item.license?.id === id ? { ...item, license: { ...item.license, state: 'revoked' } } : item,
    )
    const license = licenseRows.find((item) => item.id === id) ?? licenseRows[0]
    appendAudit('license.revoke', 'success', { paramsDigest: `吊销 License ${id}` })
    return adminOk(request, toLicenseRecord(license))
  }),

  http.get(`${mockAdminBase}/licenses/:id/download`, ({ params, request }) => {
    return adminOk(request, {
      licenseId: String(params.id),
      signedPayload: { contract_version: 'v1', signature: 'mock' },
    })
  }),

  http.get(`${mockAdminBase}/versions`, ({ request }) => {
    const url = new URL(request.url)
    const productId = url.searchParams.get('product_id') ?? url.searchParams.get('productId')
    const channel = url.searchParams.get('channel')
    const state = url.searchParams.get('state')
    const { pageNumber, pageSize } = readPageParams(request)
    const rows = versionRows
      .filter(
        (item) =>
          (!productId || item.productId === productId) &&
          (!channel || item.channel === channel) &&
          (!state || mapVersionState(item.state) === state),
      )
      .map(toVersionRecord)
    return adminOk(request, page(rows, pageNumber, pageSize))
  }),

  http.post(`${mockAdminBase}/versions`, async ({ request }) => {
    const body = await readJsonBody<VersionRecord>(request)
    const product = findProduct(body.productId)
    const version: VersionDTO = {
      id: `ver_${crypto.randomUUID().slice(0, 8)}`,
      productId: product.id,
      productCode: product.code,
      productName: product.name,
      version: body.version ?? 'v2.3.0',
      platform: 'windows',
      channel: body.channel ?? 'stable',
      state: 'draft',
      releaseSequence: versionRows.length + 41,
      rollbackAllowed: body.rollbackAllowed ?? false,
    }
    versionRows = [version, ...versionRows]
    appendAudit('version.create', 'success', { paramsDigest: `创建版本 ${version.version}` })
    return adminOk(request, toVersionRecord(version), 'created')
  }),

  http.post(`${mockAdminBase}/versions/:id/package`, ({ params, request }) => {
    const id = String(params.id)
    versionRows = versionRows.map((item) =>
      item.id === id
        ? {
            ...item,
            state: 'ready',
            checksumSha256: '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08',
          }
        : item,
    )
    return adminOk(request, {
      packageId: `pkg_${id}`,
      fileSize: 1024,
      checksum: { algorithm: 'SHA-256', value: '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08' },
      manifestSigned: true,
      signatureAlgorithm: 'Ed25519',
      releaseSequence: 44,
      release_sequence: 44,
      dbMigration: { present: true, reversible: false, scriptCount: 1, fromSchema: 2, toSchema: 3 },
      auditId: 'audit_package',
    } satisfies PackageSignResultDTO)
  }),

  http.post(`${mockAdminBase}/versions/:id/publish`, ({ params, request }) => {
    const id = String(params.id)
    versionRows = versionRows.map((item) => (item.id === id ? { ...item, state: 'published' } : item))
    const version = versionRows.find((item) => item.id === id) ?? versionRows[0]
    appendAudit('version.publish', 'success', { paramsDigest: `发布版本 ${version.version}` })
    return adminOk(request, toVersionRecord(version))
  }),

  http.post(`${mockAdminBase}/versions/:id/unpublish`, ({ params, request }) => {
    const id = String(params.id)
    versionRows = versionRows.map((item) => (item.id === id ? { ...item, state: 'archived' } : item))
    const version = versionRows.find((item) => item.id === id) ?? versionRows[0]
    appendAudit('version.unpublish', 'success', { paramsDigest: `下架版本 ${version.version}` })
    return adminOk(request, toVersionRecord(version))
  }),

  http.get(`${mockAdminBase}/versions/:id/manifest`, ({ params, request }) =>
    adminOk(request, {
      packageId: `pkg_${String(params.id)}`,
      fileSize: 1024,
      checksum: { algorithm: 'SHA-256', value: '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08' },
      manifestSigned: true,
      signatureAlgorithm: 'Ed25519',
      releaseSequence: 44,
      release_sequence: 44,
      dbMigration: { present: true, fromSchema: 2, toSchema: 3, reversible: false, scriptCount: 1 },
      auditId: 'audit_manifest',
    } satisfies PackageSignResultDTO),
  ),

  http.get(`${mockAdminBase}/audits`, ({ request }) => {
    const url = new URL(request.url)
    const keyword = url.searchParams.get('keyword')?.trim()
    const action = url.searchParams.get('action')
    const customerId = url.searchParams.get('customerId')
    const instanceId = url.searchParams.get('instanceId')
    const requestIdParam = url.searchParams.get('requestId')
    const auditId = url.searchParams.get('auditId')
    const objectType = url.searchParams.get('objectType')
    const objectId = url.searchParams.get('objectId')
    const result = url.searchParams.get('result')
    const timeFrom = url.searchParams.get('timeFrom')
    const timeTo = url.searchParams.get('timeTo')
    const { pageNumber, pageSize } = readPageParams(request)
    const entries = auditRows.map(toAuditEntry).filter((item) => {
      const occurredAt = new Date(item.occurredAt).getTime()
      const keywordMatched =
        !keyword ||
        item.operator.includes(keyword) ||
        item.paramsDigest?.includes(keyword) ||
        item.requestId.includes(keyword) ||
        item.action.includes(keyword)
      const objectMatched =
        !objectType ||
        !objectId ||
        (objectType === 'customer' && item.customerId === objectId) ||
        (objectType === 'instance' && item.instanceId === objectId) ||
        (objectType === 'license' && item.licenseId === objectId) ||
        (objectType === 'version' && (item.versionId === objectId || item.version === objectId)) ||
        (objectType === 'request' && item.requestId === objectId)

      return (
        keywordMatched &&
        (!action || item.action === action) &&
        (!customerId || item.customerId === customerId) &&
        (!instanceId || item.instanceId === instanceId) &&
        (!requestIdParam || item.requestId === requestIdParam) &&
        (!auditId || item.id === auditId) &&
        objectMatched &&
        (!result || item.result === result) &&
        (!timeFrom || occurredAt >= new Date(timeFrom).getTime()) &&
        (!timeTo || occurredAt <= new Date(timeTo).getTime())
      )
    })
    return adminOk(request, page(entries, pageNumber, pageSize))
  }),

  http.get(`${mockAdminBase}/audits/:id`, ({ params, request }) => {
    const id = String(params.id)
    return adminOk(request, toAuditEntry(auditRows.find((item) => item.id === id) ?? auditRows[0]))
  }),

  http.get(`${mockAdminBase}/health`, ({ request }) => adminOk(request, health)),
]
