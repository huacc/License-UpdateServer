import { logInfo } from '@/shared/utils/logger'

/** 按环境启动浏览器 MSW，P10~P14 默认使用 Mock。 */
export async function enableMocking() {
  if (import.meta.env.SSR || import.meta.env.VITE_USE_MOCK === 'false') {
    logInfo('mock_skip', { intent: '按环境变量跳过 MSW 启动' })
    return
  }

  const { worker } = await import('@/mocks/browser')
  logInfo('mock_start', { intent: '启动 MSW 以拦截管理面 /admin/api/v1/* 请求' })
  return worker.start({
    onUnhandledRequest: 'bypass',
    serviceWorker: {
      url: '/mockServiceWorker.js',
    },
  })
}
