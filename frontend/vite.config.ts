import { fileURLToPath, URL } from 'node:url'

import { configDefaults, defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

const backendTarget = process.env.VITE_ADMIN_API_TARGET ?? process.env.VITE_BACKEND_BASE_URL

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/setupTests.ts',
    // Playwright E2E 由 test:e2e 单独执行，避免 Vitest 误加载跨框架规格文件。
    exclude: [...configDefaults.exclude, 'tests/e2e/**'],
  },
  server: backendTarget
    ? {
        proxy: {
          // P15 真实联调时关闭 MSW，并把管理面/对客面相对路径转发到同一个后端实例。
          '/admin/api/v1': {
            target: backendTarget,
            changeOrigin: true,
          },
          '/api/contract/v1': {
            target: backendTarget,
            changeOrigin: true,
          },
        },
      }
    : undefined,
})
