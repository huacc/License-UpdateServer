import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ConfigProvider } from 'antd'
import { beforeEach, describe, expect, it } from 'vitest'
import { RouterProvider } from 'react-router-dom'

import { createAppMemoryRouter } from '@/app/routes'
import { DangerConfirmDialog } from '@/shared/components/professional'
import { t } from '@/shared/i18n'
import { useAuthStore } from '@/shared/stores/authStore'

/** 写入单管理员会话，确保 P14 受保护页面以真实路由方式进入。 */
function loginForTest() {
  window.localStorage.clear()
  useAuthStore.getState().logout()
  useAuthStore.getState().login('ops_admin', 'test_session')
}

/** 渲染带 QueryClient、Ant Design 与真实路由守卫的应用页面。 */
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

describe('P14 审计/健康页与前端测试验收', () => {
  beforeEach(() => {
    loginForTest()
  })

  it('P14.1 / G14.1：审计页支持追溯链筛选、只读详情和凭据摘要脱敏', async () => {
    const user = userEvent.setup()
    renderRoute('/audits?objectType=instance&objectId=inst_cmb_prod&direction=page')

    expect(await screen.findByRole('heading', { name: '审计日志' })).toBeInTheDocument()
    expect(await screen.findByText('已应用追溯链筛选')).toBeInTheDocument()
    expect(await screen.findByText('凭据轮换')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '编辑' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '删除' })).not.toBeInTheDocument()
    expect(screen.queryByText(/sha256:9c7d3a2ff1e0b6c4/)).not.toBeInTheDocument()

    await user.click(screen.getAllByRole('button', { name: /展开审计详情/ })[0])
    const drawer = await screen.findByRole('dialog', { name: '审计详情' })
    expect(within(drawer).getByText('request_id')).toBeInTheDocument()
    expect(within(drawer).getByText('凭据/授权码已脱敏，不展示明文')).toBeInTheDocument()
    expect(within(drawer).getByRole('link', { name: '查看实例' })).toHaveAttribute('href', '/instances/inst_cmb_prod')
  })

  it('P14.1 / G14.1：审计页按操作类型和失败结果过滤 API 鉴权失败记录', async () => {
    const user = userEvent.setup()
    renderRoute('/audits?action=api.auth_failed&result=failure')

    expect(await screen.findByText('API 鉴权失败')).toBeInTheDocument()
    expect(await screen.findByText('失败')).toBeInTheDocument()
    expect(screen.queryByText(/sha256:b4c71e00a93d2f19/)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /展开审计详情/ }))
    const drawer = await screen.findByRole('dialog', { name: '审计详情' })
    expect(within(drawer).getByText('License 已吊销或 instance_token 无效')).toBeInTheDocument()
  })

  it('P14.2 / G14.2：健康页展示 DB、存储、失败数、KeyStore 和异常态提示', async () => {
    const user = userEvent.setup()
    renderRoute('/health')

    expect(await screen.findByRole('heading', { name: '服务健康' })).toBeInTheDocument()
    expect(await screen.findByText('存在健康告警')).toBeInTheDocument()
    expect(screen.getAllByText('数据库连接').length).toBeGreaterThan(0)
    expect(screen.getAllByText('文件存储').length).toBeGreaterThan(0)
    expect(screen.getAllByText('最近失败任务').length).toBeGreaterThan(0)
    expect(screen.getByText('KeyStore')).toBeInTheDocument()
    expect(screen.getByText('已加载 merqfin-ops-2026')).toBeInTheDocument()
    expect(screen.getByText('KeyStore 仅展示 key_id 和加载状态，不返回私钥内容。')).toBeInTheDocument()
    expect(screen.queryByText(/PRIVATE KEY/)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '刷新' }))
    expect(await screen.findByText('/healthz')).toBeInTheDocument()
  })

  it('P14.3 / G14.3：响应式提示、危险操作语义和中文文案 key 化预留到位', async () => {
    const { unmount } = renderRoute('/licenses/issue')
    expect(await screen.findByText(t('responsive.operationWarning'))).toBeInTheDocument()
    unmount()

    render(
      <ConfigProvider>
        <DangerConfirmDialog
          action="revoke_license"
          confirmKeyword="测试实例"
          onConfirm={() => undefined}
          open
          targetLabel="吊销 License"
          title="危险确认"
        />
      </ConfigProvider>,
    )
    expect(await screen.findByRole('alertdialog', { name: '危险确认' })).toBeInTheDocument()
    expect(screen.getByLabelText('输入 测试实例 继续')).toBeInTheDocument()
  })
})
