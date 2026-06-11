import { expect, test, type Page } from 'playwright/test'

/** 通过真实登录页进入 OPS 控制台，依赖浏览器 MSW 返回单管理员会话。 */
async function login(page: Page) {
  await page.goto('/login')
  await page.getByLabel('管理员账号').fill('ops_admin')
  await page.getByLabel('密码').fill('ops_password')
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page.getByRole('heading', { name: '运营总览' })).toBeVisible()
}

test('P14.4 / G14.4：UC-01~UC-04 OPS Mock E2E 覆盖客户实例、签发、发布和审计查询', async ({ page }) => {
  await login(page)

  await page.goto('/customers')
  await expect(page.getByRole('heading', { name: '客户与实例' })).toBeVisible()
  await page.getByRole('button', { name: '创建客户' }).last().click()
  await page.getByLabel('客户名称').fill('广发证券')
  await page.getByLabel('联系人').fill('gf-ops@example.com')
  await page.getByRole('button', { name: /保\s*存/ }).click()
  await expect(page.getByText('客户已创建')).toBeVisible()

  await page.goto('/licenses/issue')
  await expect(page.getByText('签发 License（在线模式）')).toBeVisible()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '签发并激活' }).click()
  await expect(page.getByText('License 已签发并激活')).toBeVisible()

  await page.goto('/versions/create')
  await expect(page.getByRole('heading', { name: '创建版本' })).toBeVisible()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByLabel('上传升级包文件').setInputFiles({
    name: 'merqfin-e2e-2.4.0.tar.gz',
    mimeType: 'application/gzip',
    buffer: Buffer.from('upgrade-package'),
  })
  await expect(page.getByText('升级包已签名')).toBeVisible()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '下一步' }).click()
  await page.getByRole('button', { name: '发布' }).click()
  await expect(page.getByText('版本已发布')).toBeVisible()

  await page.goto('/audits?action=license.issue')
  await expect(page.getByRole('heading', { name: '审计日志' })).toBeVisible()
  await expect(page.getByText('签发 License').first()).toBeVisible()
  await page
    .getByRole('button', { name: /展开审计详情/ })
    .first()
    .click()
  await expect(page.getByText('审计详情')).toBeVisible()
  await expect(page.getByText('凭据/授权码已脱敏，不展示明文')).toBeVisible()
})

test('P14.3 / G14.3：小屏仅提示高风险操作应在更大屏幕执行', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await login(page)
  await page.goto('/licenses/issue')
  await expect(page.getByText('请在更大屏幕完成签发、离线出证或版本发布操作')).toBeVisible()
  await expect(page.getByRole('button', { name: '下一步' })).toBeHidden()
})
