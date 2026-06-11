import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ConfigProvider } from 'antd'
import { beforeEach, describe, expect, it } from 'vitest'
import { RouterProvider } from 'react-router-dom'

import { createAppMemoryRouter } from '@/app/routes'
import { useAuthStore } from '@/shared/stores/authStore'

/** 清理测试会话，确保每个验收用例从明确状态开始。 */
function resetAuth() {
  window.localStorage.clear()
  useAuthStore.getState().logout()
}

/** 写入测试管理员会话，用于验证受保护页面。 */
function loginForTest() {
  useAuthStore.getState().login('ops_admin', 'test_session')
}

/** 渲染真实内存路由，并补齐 React Query 与 Ant Design 上下文。 */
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

describe('P12 核心管理页面（一）验收', () => {
  beforeEach(() => {
    resetAuth()
  })

  it('P12.1 / G12.1：登录失败、限流提示、成功会话、改密入口和未授权守卫均可用', async () => {
    const user = userEvent.setup()
    const guardedView = renderRoute('/licenses')
    expect(await screen.findByRole('heading', { name: 'MerqFin OPS' })).toBeInTheDocument()
    guardedView.unmount()

    renderRoute('/login')
    await user.clear(screen.getByLabelText('管理员账号'))
    await user.type(screen.getByLabelText('管理员账号'), 'ops_admin')
    await user.type(screen.getByLabelText('密码'), 'wrong')
    await user.click(screen.getByRole('button', { name: '登录' }))
    expect(await screen.findByText('账号或密码错误，连续失败将触发限流')).toBeInTheDocument()

    await user.clear(screen.getByLabelText('密码'))
    await user.type(screen.getByLabelText('密码'), 'locked')
    await user.click(screen.getByRole('button', { name: '登录' }))
    expect(await screen.findByText('连续失败次数过多，请稍后再试')).toBeInTheDocument()

    await user.clear(screen.getByLabelText('密码'))
    await user.type(screen.getByLabelText('密码'), 'ops_password')
    await user.click(screen.getByRole('button', { name: '登录' }))
    expect(await screen.findByRole('heading', { name: '运营总览' })).toBeInTheDocument()

    await user.click(screen.getByText('ops_admin'))
    await user.click(await screen.findByText('修改密码'))
    await user.type(screen.getByLabelText('当前密码'), 'ops_password')
    await user.type(screen.getByLabelText('新密码'), 'ops_password2')
    await user.type(screen.getByLabelText('确认新密码'), 'ops_password2')
    await user.click(screen.getByRole('button', { name: /保\s*存/ }))
    expect(await screen.findByText('密码已更新')).toBeInTheDocument()
  }, 12000)

  it('P12.2 / G12.2：运营总览展示指标、待办、服务健康、近期审计和可跳转入口', async () => {
    loginForTest()
    renderRoute('/overview')

    expect(await screen.findByRole('heading', { name: '运营总览' })).toBeInTheDocument()
    expect(await screen.findByLabelText('有效 License')).toBeInTheDocument()
    for (const label of ['有效 License', '即将到期', '已吊销', '活跃实例', '待发布版本']) {
      expect(screen.getByLabelText(label)).toBeInTheDocument()
    }
    for (const block of [
      '待处理事项',
      '即将到期 License',
      '续租异常',
      '待发布版本',
      '服务健康',
      '最近审计',
      '快捷操作',
    ]) {
      expect(screen.getAllByText(block).length).toBeGreaterThan(0)
    }
    expect((await screen.findAllByText('华泰证券 / 测试实例')).length).toBeGreaterThan(0)
    expect(screen.getByText('v2.2.0 / stable')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '查看健康详情' })).toHaveAttribute('href', '/health')
    expect(screen.getByRole('link', { name: '签发 License' })).toHaveAttribute('href', '/licenses/issue')
  }, 12000)

  it('P12.3 / G12.3：客户实例布局、客户创建编辑停用、实例创建和停用护栏均可用', async () => {
    loginForTest()
    const user = userEvent.setup()
    renderRoute('/customers')

    expect(await screen.findByRole('heading', { name: '客户与实例' })).toBeInTheDocument()
    expect(screen.getAllByText('客户列表').length).toBeGreaterThan(0)
    expect(await screen.findByText('生产实例')).toBeInTheDocument()
    expect(screen.getAllByText('v2.0.1').length).toBeGreaterThan(0)
    expect(screen.getByText('5 分钟前')).toBeInTheDocument()

    await user.click(screen.getAllByRole('button', { name: '创建客户' }).at(-1)!)
    await user.type(screen.getByLabelText('客户名称'), '国信证券')
    await user.type(screen.getByLabelText('联系人'), 'gx@example.com')
    await user.click(screen.getByRole('button', { name: /保\s*存/ }))
    expect(await screen.findByText('客户已创建')).toBeInTheDocument()
    expect((await screen.findAllByText('国信证券')).length).toBeGreaterThan(0)
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    await user.click(screen.getByRole('button', { name: '编辑客户' }))
    await user.clear(screen.getByLabelText('联系人'))
    await user.type(screen.getByLabelText('联系人'), 'gx-ops@example.com')
    await user.click(screen.getByRole('button', { name: /保\s*存/ }))
    expect(await screen.findByText('客户已更新')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    const createInstanceButton = await screen.findByRole('button', { name: '创建实例' })
    await waitFor(() => expect(createInstanceButton).toBeEnabled())
    await user.click(createInstanceButton)
    const instanceDialog = await screen.findByRole('dialog')
    await user.type(within(instanceDialog).getByLabelText('实例名称'), '灰度实例')
    await user.click(within(instanceDialog).getByRole('button', { name: /保\s*存/ }))
    expect(await screen.findByText('实例已创建')).toBeInTheDocument()
    expect(await screen.findByText('灰度实例')).toBeInTheDocument()

    await user.click(screen.getByText('华泰证券'))
    await user.click(screen.getByRole('button', { name: '停用客户' }))
    await user.type(screen.getByLabelText('输入 华泰证券 继续'), '华泰证券')
    await user.click(screen.getByRole('button', { name: /确\s*认/ }))
    expect(await screen.findByText('客户已停用')).toBeInTheDocument()
    expect(await screen.findByText('客户已停用，关联实例不可激活或续租。')).toBeInTheDocument()
  }, 12000)

  it('P12.4 / G12.4：实例详情展示全部关键块、脱敏凭据、指纹 schema、租约倒计时和危险凭据操作', async () => {
    loginForTest()
    const user = userEvent.setup()
    renderRoute('/instances/inst_cmb_prod')

    expect(await screen.findByRole('heading', { name: '实例详情' })).toBeInTheDocument()
    expect(await screen.findByText('当前 License')).toBeInTheDocument()
    for (const block of ['当前 License', '机器绑定', '运行状态', '实例凭据', '基础信息']) {
      expect(screen.getAllByText(block).length).toBeGreaterThan(0)
    }
    expect(screen.getByText('指纹 schema 版本')).toBeInTheDocument()
    expect(screen.getByText('inst_live_••••••3a2f')).toBeInTheDocument()
    expect(screen.getByText('租约版本 7')).toBeInTheDocument()
    const auditLinks = screen.getAllByRole('link', { name: '查看审计' })
    expect(
      auditLinks.some(
        (link) =>
          link.getAttribute('href') ===
          '/audits?requestId=req_inst_cmb_prod&objectType=instance&objectId=inst_cmb_prod&direction=page',
      ),
    ).toBe(true)

    await user.click(screen.getByRole('button', { name: '吊销凭据' }))
    const dialog = await screen.findByRole('dialog', { name: '吊销实例凭据' })
    await user.type(within(dialog).getByLabelText('输入 生产实例 继续'), '生产实例')
    await user.click(within(dialog).getByRole('button', { name: /确\s*认/ }))
    expect(await screen.findByText('实例凭据已吊销')).toBeInTheDocument()
    await waitFor(() => expect(screen.getAllByText('已吊销').length).toBeGreaterThan(0))
  }, 12000)
})
