import { existsSync, readdirSync } from 'node:fs'
import path from 'node:path'

import { defineConfig, devices } from 'playwright/test'

/** 自动查找本机 Playwright Chromium 完整浏览器，避免 headless shell 未完整下载时 E2E 无法启动。 */
function resolveLocalChromiumExecutable(): string | undefined {
  const localAppData = process.env.LOCALAPPDATA
  if (!localAppData) {
    return undefined
  }
  const browserCacheDir = path.join(localAppData, 'ms-playwright')
  if (!existsSync(browserCacheDir)) {
    return undefined
  }

  const chromiumDirs = readdirSync(browserCacheDir)
    .filter((name) => name.startsWith('chromium-'))
    .sort()
    .reverse()
  for (const dir of chromiumDirs) {
    const executable = path.join(browserCacheDir, dir, 'chrome-win64', 'chrome.exe')
    if (existsSync(executable)) {
      return executable
    }
  }
  return undefined
}

const chromiumExecutable = resolveLocalChromiumExecutable()

/** P14 Mock E2E 配置：使用 Vite dev server 与浏览器 MSW，不依赖真实后端。 */
export default defineConfig({
  testDir: './tests/e2e',
  testIgnore: ['**/p15.*.spec.ts'],
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  use: {
    baseURL: 'http://127.0.0.1:5174',
    launchOptions: chromiumExecutable ? { executablePath: chromiumExecutable } : undefined,
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'npm run dev -- --port 5174',
    reuseExistingServer: true,
    timeout: 60_000,
    url: 'http://127.0.0.1:5174',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
})
