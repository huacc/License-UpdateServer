import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ConfigProvider } from 'antd'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RouterProvider } from 'react-router-dom'

import { createAppMemoryRouter } from '@/app/routes'
import { useAuthStore } from '@/shared/stores/authStore'

/** 清理并写入单管理员测试会话，确保 P13 页面从已登录状态进入。 */
function loginForTest() {
  window.localStorage.clear()
  useAuthStore.getState().logout()
  useAuthStore.getState().login('ops_admin', 'test_session')
}

/** 渲染完整应用路由，真实挂载 P13 页面依赖的 QueryClient 与 Ant Design 上下文。 */
function renderRoute(path: string) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })
  return render(
    <ConfigProvider>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={createAppMemoryRouter([path])} />
      </QueryClientProvider>
    </ConfigProvider>,
  )
}

describe('P13 核心管理页面（二）验收', () => {
  beforeEach(() => {
    loginForTest()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('P13.1 / G13.1：在线签发向导完整回显并展示 Ed25519 签名结果', async () => {
    const user = userEvent.setup()
    renderRoute('/licenses/issue')

    expect(await screen.findByText('签发 License（在线模式）')).toBeInTheDocument()
    expect(await screen.findByText('已登记机器指纹')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '下一步' }))
    expect(await screen.findByText('授权功能')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '下一步' }))
    expect(await screen.findByText('续租周期')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '下一步' }))
    expect(await screen.findByText('确认即签发')).toBeInTheDocument()
    expect(screen.getByText('私钥仅在服务端使用，不下发、不展示')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '签发并激活' }))
    expect(await screen.findByText('License 已签发')).toBeInTheDocument()
    expect(await screen.findByText('License 已签发并激活')).toBeInTheDocument()
    expect(screen.getAllByText('已签名').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Ed25519').length).toBeGreaterThan(0)
  })

  it('P13.1 / G13.1：离线签发完成机器码核验、factor_hashes 回显和 License 下载入口', async () => {
    const user = userEvent.setup()
    renderRoute('/licenses/offline-issue')

    expect(await screen.findByText('签发 License（离线模式）')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '下一步' }))

    const machineCodeFile = new File(['{"instance_id":"inst_cmb_prod"}'], 'cmb-prod.mfcode', {
      type: 'application/json',
    })
    await user.upload(screen.getByLabelText('上传机器码文件'), machineCodeFile)
    expect(await screen.findByText('机器码有效')).toBeInTheDocument()
    expect(screen.getByText('因子摘要')).toBeInTheDocument()
    expect(screen.getByText('指纹 schema')).toBeInTheDocument()
    expect(screen.getByText('mc-fp-v1')).toBeInTheDocument()
    expect(screen.getByText('仅包含摘要')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '下一步' }))
    await user.click(screen.getByRole('button', { name: '下一步' }))
    await user.click(screen.getByRole('button', { name: '下一步' }))
    expect(await screen.findByText('确认即签发')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '签发并下载 License' }))
    expect((await screen.findAllByText('离线 License 已生成')).length).toBeGreaterThan(0)
    Object.defineProperty(URL, 'createObjectURL', { value: vi.fn(() => 'blob:license'), configurable: true })
    Object.defineProperty(URL, 'revokeObjectURL', { value: vi.fn(), configurable: true })
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    await user.click(await screen.findByRole('button', { name: '下载 License 文件' }))
    await waitFor(() => expect(anchorClick).toHaveBeenCalled())
    expect(URL.createObjectURL).toHaveBeenCalled()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:license')
    expect(await screen.findByText('License 文件已下载')).toBeInTheDocument()
  })

  it('P13.2 / G13.2：License 列表支持筛选、续租/重新签发入口和吊销护栏', async () => {
    const user = userEvent.setup()
    renderRoute('/licenses')

    expect(await screen.findByText('License 台账')).toBeInTheDocument()
    expect(screen.getAllByText(/有效 \d+/).length).toBeGreaterThan(0)
    await user.click(screen.getByRole('tab', { name: /即将到期/ }))
    await user.type(screen.getByLabelText('搜索 License ID 或客户'), '华泰证券')
    expect(await screen.findByText('lic_htsc_001')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '续租' })).toHaveAttribute('href', '/licenses/issue')
    expect(screen.getByRole('link', { name: '重新签发' })).toHaveAttribute('href', '/licenses/issue')

    await user.click(screen.getByRole('button', { name: '吊销' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('吊销原因')).toBeInTheDocument()
    await user.type(within(dialog).getByLabelText('输入 测试实例 继续'), '测试实例')
    await user.click(within(dialog).getByRole('button', { name: /确\s*认/ }))
    expect(await screen.findByText('License 已吊销')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /已吊销/ }))
    expect(await screen.findByText('lic_htsc_001')).toBeInTheDocument()
    expect(screen.getAllByText('已吊销').length).toBeGreaterThan(0)
  })

  it('P13.3 / G13.3：版本发布向导回显 release_sequence、rollback_allowed、迁移脚本并完成下架护栏', async () => {
    const user = userEvent.setup()
    renderRoute('/versions/create')

    expect(await screen.findByRole('heading', { name: '创建版本' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '下一步' }))
    const packageFile = new File(['upgrade-package'], 'merqfin-2.4.0.tar.gz', {
      type: 'application/gzip',
    })
    await user.upload(screen.getByLabelText('上传升级包文件'), packageFile)
    expect(await screen.findByText('升级包已签名')).toBeInTheDocument()
    expect(screen.getAllByText('发布序号').length).toBeGreaterThan(0)

    await user.click(screen.getByRole('button', { name: '下一步' }))
    await user.click(screen.getByRole('checkbox', { name: '包含 migrations/ 目录' }))
    expect(
      await screen.findByText('声明 db_migration.migrates=true 但缺少 migrations/ 目录，禁止发布'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '下一步' }))
    await waitFor(() => expect(screen.getByRole('button', { name: '发布' })).toBeDisabled())

    await user.click(screen.getByRole('button', { name: '上一步' }))
    await user.click(screen.getByRole('checkbox', { name: '包含 migrations/ 目录' }))
    await user.click(screen.getByRole('button', { name: '下一步' }))
    expect(await screen.findByText('release_sequence')).toBeInTheDocument()
    expect(screen.getByText('rollback_allowed')).toBeInTheDocument()
    expect(screen.getByText('1 个（已纳入 checksum）')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '发布' }))
    expect(await screen.findByText('版本已发布')).toBeInTheDocument()

    await user.click(await screen.findByRole('link', { name: '查看版本列表' }))
    expect((await screen.findAllByText('版本列表')).length).toBeGreaterThan(0)
    await user.click(screen.getByRole('tab', { name: /已发布/ }))
    const versionCells = await screen.findAllByText('v2.4.0')
    const row = versionCells
      .map((cell) => cell.closest('tr'))
      .find((item): item is HTMLTableRowElement => Boolean(item))
    expect(row).not.toBeNull()
    await user.click(within(row as HTMLElement).getByRole('button', { name: '下架' }))
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText('输入 v2.4.0 继续'), 'v2.4.0')
    await user.click(within(dialog).getByRole('button', { name: /确\s*认/ }))
    expect(await screen.findByText('版本已下架')).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: /已下架/ }))
    expect((await screen.findAllByText('v2.4.0')).length).toBeGreaterThan(0)
  }, 12000)
})
