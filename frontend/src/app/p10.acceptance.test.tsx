import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ConfigProvider } from 'antd'
import { beforeEach, describe, expect, it } from 'vitest'
import { RouterProvider } from 'react-router-dom'

import { createAppMemoryRouter } from '@/app/routes'
import { colors, spacing, typography } from '@/design-system/tokens'
import { StatusBadge } from '@/shared/components/StatusBadge/StatusBadge'
import { useAuthStore } from '@/shared/stores/authStore'
import type { AdminPage, AdminResponse, CustomerDTO, HealthDTO } from '@/shared/types/api'

/** 清理测试间管理员会话。 */
function resetAuth() {
  useAuthStore.getState().logout()
}

/** 让内存路由以已登录状态渲染。 */
function loginForTest() {
  useAuthStore.getState().login('ops_admin', 'test_session')
}

/** 渲染指定路径，复用真实路由守卫、React Query 和全局布局。 */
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

describe('P10 前端工程初始化与设计系统验收', () => {
  beforeEach(() => {
    window.localStorage.clear()
    resetAuth()
  })

  it('设计令牌和状态徽章与 UI §2 对齐', () => {
    render(<StatusBadge state="lease_grace" />)

    expect(colors.primary600).toBe('#096dd9')
    expect(colors.licenseValid).toBe('#52c41a')
    expect(colors.licenseRestricted).toBe('#cf1322')
    expect(typography.fontSize2xl).toBe(22)
    expect(spacing.radiusLg).toBe(8)
    expect(screen.getByText('宽限期').closest('.status-badge')).toHaveAttribute('data-state', 'lease_grace')
  })

  it('全局布局尺寸、导航结构与单管理员模型符合 UI §3', async () => {
    loginForTest()
    const user = userEvent.setup()
    renderRoute('/customers')

    expect(await screen.findByRole('heading', { name: '客户与实例' })).toBeInTheDocument()
    expect(screen.getByText('运营总览')).toBeInTheDocument()
    expect(screen.getAllByText('License').length).toBeGreaterThan(0)
    expect(screen.getByText('版本发布')).toBeInTheDocument()
    expect(screen.getByText('审计日志')).toBeInTheDocument()
    expect(screen.getByText('系统')).toBeInTheDocument()
    expect(screen.queryByText('用户权限')).not.toBeInTheDocument()

    const topbar = document.querySelector('.ops-topbar')
    const sidenav = document.querySelector('.ops-sidenav')
    const pageHeader = document.querySelector('.ops-page-header')
    expect(topbar).not.toBeNull()
    expect(sidenav).not.toBeNull()
    expect(pageHeader).not.toBeNull()
    expect(getComputedStyle(topbar as Element).height).toBe('64px')
    expect(getComputedStyle(sidenav as Element).width).toBe('220px')
    expect(getComputedStyle(pageHeader as Element).height).toBe('72px')

    await user.click(screen.getByLabelText('折叠导航'))
    await waitFor(() => expect(sidenav).toHaveClass('ops-sidenav--collapsed'))
  })

  it('未登录访问主路由会跳转登录页，登录后核心路由可访问', async () => {
    const loginView = renderRoute('/licenses')
    expect(await screen.findByRole('heading', { name: 'MerqFin OPS' })).toBeInTheDocument()
    loginView.unmount()

    loginForTest()
    const routeCases = [
      ['/overview', '运营总览'],
      ['/customers', '客户与实例'],
      ['/instances/inst_cmb_prod', '实例详情'],
      ['/licenses', 'License 管理'],
      ['/licenses/issue', '在线签发'],
      ['/licenses/offline-issue', '离线签发'],
      ['/versions', '版本发布'],
      ['/versions/create', '创建版本'],
      ['/audits', '审计日志'],
      ['/health', '服务健康'],
    ] as const

    for (const [path, title] of routeCases) {
      const view = renderRoute(path)
      expect(await screen.findByRole('heading', { name: title })).toBeInTheDocument()
      view.unmount()
    }
  })

  it('MSW 管理面 Mock 返回 camelCase 字段和 P9 管理面包络', async () => {
    const customerResponse = await fetch('http://localhost/admin/api/v1/customers')
    const customerPayload = (await customerResponse.json()) as AdminResponse<AdminPage<CustomerDTO>>
    const healthResponse = await fetch('http://localhost/admin/api/v1/health')
    const healthPayload = (await healthResponse.json()) as AdminResponse<HealthDTO>

    expect(customerPayload.success).toBe(true)
    expect(customerPayload.requestId).toMatch(/^mock_/)
    expect(customerPayload.data.items[0]).toHaveProperty('instanceCount')
    expect(customerPayload.data.items[0]).not.toHaveProperty('instance_count')
    expect(healthPayload.data).toHaveProperty('serverTime')
    expect(healthPayload.data).not.toHaveProperty('server_time')
  })
})
