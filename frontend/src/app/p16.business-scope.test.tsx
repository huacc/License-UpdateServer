import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ConfigProvider } from 'antd'
import { beforeEach, describe, expect, it } from 'vitest'
import { RouterProvider } from 'react-router-dom'

import { createAppMemoryRouter } from '@/app/routes'
import { useAuthStore } from '@/shared/stores/authStore'

/** 写入测试管理员会话，保证业务归属页面以登录状态打开。 */
function loginForTest() {
  window.localStorage.clear()
  useAuthStore.getState().logout()
  useAuthStore.getState().login('ops_admin', 'test_session')
}

/** 渲染真实内存路由，复用 React Query 与 Ant Design 上下文。 */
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

describe('P16 业务归属扩展验收', () => {
  beforeEach(() => {
    loginForTest()
  })

  it('产品管理页支持产品列表、筛选和创建产品', async () => {
    const user = userEvent.setup()
    renderRoute('/products')

    expect(await screen.findByRole('heading', { name: '产品管理' })).toBeInTheDocument()
    expect(await screen.findByText('MerqFin')).toBeInTheDocument()
    expect(await screen.findByText('OPS AI')).toBeInTheDocument()

    await user.type(screen.getByLabelText('搜索产品'), 'OPS')
    expect(await screen.findByText('ops-ai')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('搜索产品'))

    await user.click(screen.getAllByRole('button', { name: '创建产品' }).at(-1)!)
    await user.type(await screen.findByLabelText('产品编码'), 'risk-ai')
    await user.type(screen.getByLabelText('产品名称'), 'Risk AI')
    await user.type(screen.getByLabelText('说明'), '风险分析产品')
    await user.click(screen.getByRole('button', { name: /保\s*存/ }))

    expect(await screen.findByText('产品已创建')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(await screen.findByText('Risk AI')).toBeInTheDocument()
  })
})
