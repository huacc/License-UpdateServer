import { expect, test, type APIResponse, type Page } from 'playwright/test'

const adminUsername = 'ops_admin'
const adminPassword = 'ops_password'
const seedCustomerName = 'P15种子客户'
const seedInstanceName = 'P15种子实例'
const seedOfflineInstanceName = 'P15离线实例'
const seedInstanceId = 'inst_p15_seed'
const seedOfflineInstanceId = 'inst_p15_offline'
const fingerprint = '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08'
const factorHashes = { cpu: '9f86d081884c7d65', mac: '3b8c4f6e1b0a3978' }

/** 通过真实登录页进入 OPS 控制台，并由后端签发真实会话。 */
async function login(page: Page) {
  await page.goto('/login')
  await page.getByLabel('管理员账号').fill(adminUsername)
  await page.getByLabel('密码').fill(adminPassword)
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page.getByRole('heading', { name: '运营总览' })).toBeVisible()
}

/** 从浏览器本地会话读取真实后端返回的管理员 Bearer token。 */
async function readAdminToken(page: Page): Promise<string> {
  return page.evaluate(() => {
    const raw = window.localStorage.getItem('mc_ops_admin_session')
    if (!raw) {
      throw new Error('管理员会话不存在')
    }
    return JSON.parse(raw).sessionToken as string
  })
}

/** 校验管理面响应包络，保证真实后端统一解包契约可用。 */
async function expectAdminOk(response: APIResponse) {
  expect(response.status()).toBe(200)
  const body = await response.json()
  expect(body).toMatchObject({ success: true })
  expect(body.requestId).toBeTruthy()
  return body
}

/** 选择 Ant Design Select 下拉项。 */
async function selectOption(page: Page, label: string, optionText: string) {
  const formItem = page
    .locator('.ant-form-item')
    .filter({ has: page.locator('.ant-form-item-label', { hasText: label }) })
    .first()
  await formItem.locator('.ant-select-selector').click()
  const dropdown = page.locator('.ant-select-dropdown:not(.ant-select-dropdown-hidden)').last()
  await dropdown.getByText(optionText, { exact: true }).click()
}

/** 生成契约机器码 JSON。 */
function machineCode(instanceId: string) {
  return {
    contract_version: 'v1',
    fingerprint_schema_version: '1',
    instance_id: instanceId,
    machine_fingerprint_hash: fingerprint,
    fingerprint_factors: ['cpu', 'mac'],
    factor_hashes: factorHashes,
    platform: 'windows',
    generated_at: new Date().toISOString(),
    app_version: 'v8.0.0',
  }
}

/** 生成最小 zip 包，包含 migrations/ 目录，满足真实后端迁移脚本检测。 */
function createZipWithMigration(): Buffer {
  const fileName = 'migrations/20260611__p15.sql'
  const content = Buffer.from('select 1;')
  const name = Buffer.from(fileName)
  const crc = crc32(content)
  const localHeader = Buffer.alloc(30)
  localHeader.writeUInt32LE(0x04034b50, 0)
  localHeader.writeUInt16LE(20, 4)
  localHeader.writeUInt16LE(0, 6)
  localHeader.writeUInt16LE(0, 8)
  localHeader.writeUInt16LE(0, 10)
  localHeader.writeUInt16LE(0, 12)
  localHeader.writeUInt32LE(crc, 14)
  localHeader.writeUInt32LE(content.length, 18)
  localHeader.writeUInt32LE(content.length, 22)
  localHeader.writeUInt16LE(name.length, 26)
  localHeader.writeUInt16LE(0, 28)

  const centralHeader = Buffer.alloc(46)
  centralHeader.writeUInt32LE(0x02014b50, 0)
  centralHeader.writeUInt16LE(20, 4)
  centralHeader.writeUInt16LE(20, 6)
  centralHeader.writeUInt16LE(0, 8)
  centralHeader.writeUInt16LE(0, 10)
  centralHeader.writeUInt16LE(0, 12)
  centralHeader.writeUInt16LE(0, 14)
  centralHeader.writeUInt32LE(crc, 16)
  centralHeader.writeUInt32LE(content.length, 20)
  centralHeader.writeUInt32LE(content.length, 24)
  centralHeader.writeUInt16LE(name.length, 28)
  centralHeader.writeUInt16LE(0, 30)
  centralHeader.writeUInt16LE(0, 32)
  centralHeader.writeUInt16LE(0, 34)
  centralHeader.writeUInt16LE(0, 36)
  centralHeader.writeUInt32LE(0, 38)
  centralHeader.writeUInt32LE(0, 42)

  const localRecord = Buffer.concat([localHeader, name, content])
  const centralRecord = Buffer.concat([centralHeader, name])
  const end = Buffer.alloc(22)
  end.writeUInt32LE(0x06054b50, 0)
  end.writeUInt16LE(0, 4)
  end.writeUInt16LE(0, 6)
  end.writeUInt16LE(1, 8)
  end.writeUInt16LE(1, 10)
  end.writeUInt32LE(centralRecord.length, 12)
  end.writeUInt32LE(localRecord.length, 16)
  end.writeUInt16LE(0, 20)
  return Buffer.concat([localRecord, centralRecord, end])
}

/** 计算 zip 本地头需要的 CRC32。 */
function crc32(input: Buffer): number {
  let crc = 0xffffffff
  for (const byte of input) {
    crc ^= byte
    for (let index = 0; index < 8; index += 1) {
      crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0)
    }
  }
  return (crc ^ 0xffffffff) >>> 0
}

/** 通过真实对客面完成激活、续租和 token 轮换。 */
async function activateAndRenew(page: Page) {
  const activation = await page.request.post('/api/contract/v1/licenses/activations', {
    data: {
      contract_version: 'v1',
      activation_code: 'activation-p15-primary',
      instance_id: seedInstanceId,
      machine_fingerprint_hash: fingerprint,
      fingerprint_schema_version: '1',
      factor_hashes: factorHashes,
      platform: 'windows',
      app_version: 'v8.0.0',
      nonce: `nonce_activation_${Date.now()}`,
      request_time: new Date().toISOString(),
    },
  })
  expect(activation.status()).toBe(200)
  const activationBody = await activation.json()
  expect(activationBody.instance_token).toBeTruthy()
  expect(activationBody.license.signature_algorithm).toBe('Ed25519')

  const renewal = await page.request.post('/api/contract/v1/licenses/leases', {
    data: {
      contract_version: 'v1',
      instance_id: seedInstanceId,
      license_id: activationBody.license.license_id,
      machine_fingerprint_hash: fingerprint,
      current_lease_id: activationBody.lease.lease_id,
      nonce: `nonce_renew_${Date.now()}`,
      request_time: new Date().toISOString(),
      rotate_token: true,
    },
    headers: { Authorization: `Bearer ${activationBody.instance_token}` },
  })
  expect(renewal.status()).toBe(200)
  const renewalBody = await renewal.json()
  expect(renewalBody.status).toBe('active')
  expect(renewalBody.next_instance_token).toBeTruthy()
  return {
    instanceToken: renewalBody.next_instance_token as string,
    licenseId: activationBody.license.license_id as string,
    leaseId: renewalBody.lease.lease_id as string,
  }
}

test('P15.1 / G15.1：真实后端管理面 7 组接口打通且错误包络一致', async ({ page, request }) => {
  await login(page)
  const token = await readAdminToken(page)
  const headers = { Authorization: `Bearer ${token}` }
  const paths = ['/auth/me', '/customers', '/instances', '/licenses', '/versions', '/audits', '/health']
  for (const path of paths) {
    const body = await expectAdminOk(await page.request.get(`/admin/api/v1${path}`, { headers }))
    if (path === '/health') {
      expect(body.data.environment).toBe('p15')
    }
  }

  const customers = await expectAdminOk(await page.request.get('/admin/api/v1/customers', { headers }))
  expect(Object.keys(customers.data.items[0])).toContain('createdAt')
  expect(Object.keys(customers.data.items[0])).not.toContain('created_at')

  const unauthorized = await request.get('/admin/api/v1/customers', {
    headers: { Authorization: 'Bearer forged-token' },
  })
  expect(unauthorized.status()).toBe(401)
  await expect(unauthorized.json()).resolves.toMatchObject({ success: false, errorCode: 'OPS-0401' })
})

test('P15.2-P15.3 / G15.2-G15.5：真实后端 UC-01~04、对客链路、安全护栏和双健康通过', async ({ page }) => {
  await login(page)
  const token = await readAdminToken(page)
  const adminHeaders = { Authorization: `Bearer ${token}` }

  await page.goto('/customers')
  await page.getByRole('button', { name: '创建客户' }).first().click()
  await page.getByLabel('客户名称').fill('P15浏览器客户')
  await page.getByLabel('联系人').fill('p15-browser@example.com')
  await page.getByRole('button', { name: /保\s*存/ }).click()
  await expect(page.getByText('客户已创建')).toBeVisible()
  await page.getByRole('button', { name: '创建实例' }).click()
  await page.getByLabel('实例名称').fill('P15浏览器实例')
  await page.getByRole('button', { name: /保\s*存/ }).click()
  await expect(page.getByText('实例已创建')).toBeVisible()
  await expect(page.getByText('P15浏览器实例')).toBeVisible()

  await page.goto('/licenses/issue')
  await selectOption(page, '客户', seedCustomerName)
  await selectOption(page, '实例', seedInstanceName)
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '签发并激活' }).click()
  await expect(page.getByText('License 已签发', { exact: true })).toBeVisible()

  await page.goto('/licenses/offline-issue')
  await selectOption(page, '客户', seedCustomerName)
  await selectOption(page, '实例', seedOfflineInstanceName)
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByLabel('上传机器码文件').setInputFiles({
    name: 'p15-machine-code.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify(machineCode(seedOfflineInstanceId))),
  })
  await expect(page.getByText('机器码已解析')).toBeVisible()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '签发并下载 License' }).click()
  await expect(page.getByText('离线 License 已生成', { exact: true }).first()).toBeVisible()

  const credential = await activateAndRenew(page)

  await page.goto('/versions/create')
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByLabel('上传升级包文件').setInputFiles({
    name: 'merqfin-p15-2.4.0.zip',
    mimeType: 'application/zip',
    buffer: createZipWithMigration(),
  })
  await expect(page.getByText('升级包已签名')).toBeVisible()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '发布' }).click()
  await expect(page.getByText('版本已发布', { exact: true }).first()).toBeVisible()

  const updateCheck = await page.request.post('/api/contract/v1/updates/check', {
    data: {
      contract_version: 'v1',
      instance_id: seedInstanceId,
      current_version: 'v2.2.0',
      platform: 'windows',
      license_status_digest: 'valid',
      channel: 'stable',
    },
    headers: { Authorization: `Bearer ${credential.instanceToken}` },
  })
  expect(updateCheck.status()).toBe(200)
  const updateBody = await updateCheck.json()
  expect(updateBody.update_available).toBe(true)
  expect(updateBody.release_sequence).toBeGreaterThan(0)

  const grant = await page.request.post('/api/contract/v1/updates/download-grant', {
    data: {
      contract_version: 'v1',
      instance_id: seedInstanceId,
      version: updateBody.latest_version,
      license_status_digest: 'valid',
      nonce: `nonce_grant_${Date.now()}`,
      request_time: new Date().toISOString(),
      platform: 'windows',
    },
    headers: { Authorization: `Bearer ${credential.instanceToken}` },
  })
  expect(grant.status()).toBe(200)
  const grantBody = await grant.json()
  const download = await page.request.get(grantBody.download_url)
  expect(download.status()).toBe(200)
  const reusedDownload = await page.request.get(grantBody.download_url)
  expect(reusedDownload.status()).toBe(403)
  await expect(reusedDownload.json()).resolves.toMatchObject({ error_code: 'UPG-2003' })

  await page.goto('/customers')
  await page.getByText(seedCustomerName).click()
  const seedRow = page.getByText(seedInstanceName).locator('xpath=ancestor::tr')
  await seedRow.getByRole('button', { name: '停用' }).click()
  const disableDialog = page.getByRole('dialog', { name: '停用实例' })
  await disableDialog.getByRole('textbox').fill(seedInstanceName)
  await disableDialog.getByRole('button', { name: /确\s*认/ }).click()
  await expect(page.getByText('实例已停用')).toBeVisible()

  const disabledActivation = await page.request.post('/api/contract/v1/licenses/activations', {
    data: {
      contract_version: 'v1',
      activation_code: 'activation-p15-disabled',
      instance_id: seedInstanceId,
      machine_fingerprint_hash: fingerprint,
      fingerprint_schema_version: '1',
      factor_hashes: factorHashes,
      platform: 'windows',
      app_version: 'v8.0.0',
      nonce: `nonce_disabled_${Date.now()}`,
      request_time: new Date().toISOString(),
    },
  })
  expect(disabledActivation.status()).toBe(403)
  await expect(disabledActivation.json()).resolves.toMatchObject({ error_code: 'LIC-1003' })

  const disabledRenewal = await page.request.post('/api/contract/v1/licenses/leases', {
    data: {
      contract_version: 'v1',
      instance_id: seedInstanceId,
      license_id: credential.licenseId,
      machine_fingerprint_hash: fingerprint,
      current_lease_id: credential.leaseId,
      nonce: `nonce_disabled_renew_${Date.now()}`,
      request_time: new Date().toISOString(),
    },
    headers: { Authorization: `Bearer ${credential.instanceToken}` },
  })
  expect(disabledRenewal.status()).toBe(403)
  await expect(disabledRenewal.json()).resolves.toMatchObject({ error_code: 'LIC-1003' })

  await page.goto('/audits?action=license.issue')
  await expect(page.getByRole('heading', { name: '审计日志' })).toBeVisible()
  await expect(page.getByText('签发 License').first()).toBeVisible()
  await page
    .getByRole('button', { name: /展开审计详情/ })
    .first()
    .click()
  await expect(page.getByText('审计详情')).toBeVisible()
  await expect(page.getByText('凭据/授权码已脱敏，不展示明文')).toBeVisible()
  await expect(page.locator('body')).not.toContainText('activation-p15-primary')
  await expect(page.locator('body')).not.toContainText('PRIVATE KEY')

  const contractHealth = await page.request.get('/api/contract/v1/health')
  expect(contractHealth.status()).toBe(200)
  await expect(contractHealth.json()).resolves.toMatchObject({ contract_version: 'v1', status: 'ok' })
  const adminHealth = await expectAdminOk(await page.request.get('/admin/api/v1/health', { headers: adminHeaders }))
  expect(
    adminHealth.data.checks.some(
      (item: { name: string; status: string }) => item.name === 'keystore' && item.status === 'ok',
    ),
  ).toBe(true)
})
