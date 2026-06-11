import { existsSync, readdirSync } from 'node:fs'
import path from 'node:path'

import { defineConfig, devices } from 'playwright/test'

/** 自动查找本机 Playwright Chromium 完整浏览器，避免 headless shell 未完整下载时联调无法启动。 */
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
const frontendRoot = process.cwd()
const backendRoot = path.resolve(frontendRoot, '..', 'backend')
const backendPython = path.join(backendRoot, '.venv', 'Scripts', 'python.exe')
const backendBaseUrl = 'http://127.0.0.1:8001'
const frontendBaseUrl = 'http://127.0.0.1:5175'

/** P15 真实前后端联调配置：关闭 MSW，经 Vite proxy 访问真实 FastAPI 后端。 */
export default defineConfig({
  testDir: './tests/e2e',
  testMatch: ['**/p15.*.spec.ts'],
  timeout: 90_000,
  expect: {
    timeout: 15_000,
  },
  use: {
    baseURL: frontendBaseUrl,
    launchOptions: chromiumExecutable ? { executablePath: chromiumExecutable } : undefined,
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: `"${backendPython}" scripts\\p15_prepare_env.py && "${backendPython}" -m uvicorn app.main:app --host 127.0.0.1 --port 8001`,
      cwd: backendRoot,
      env: {
        ...process.env,
        DATABASE_URL: 'sqlite+aiosqlite:///./p15_ops.db',
        OPS_PRIVATE_KEY_PATH: 'keys/p15_ops_private_key.pem',
        OPS_KEY_ID: 'p15-test-key',
        STORAGE_PACKAGES_DIR: 'storage/p15/packages',
        STORAGE_LICENSES_DIR: 'storage/p15/licenses',
        ENVIRONMENT: 'p15',
      },
      reuseExistingServer: false,
      timeout: 60_000,
      url: `${backendBaseUrl}/api/contract/v1/health`,
    },
    {
      command: 'npm run dev -- --port 5175',
      env: {
        ...process.env,
        VITE_ADMIN_API_TARGET: backendBaseUrl,
        VITE_BACKEND_BASE_URL: backendBaseUrl,
        VITE_USE_MOCK: 'false',
      },
      reuseExistingServer: false,
      timeout: 60_000,
      url: frontendBaseUrl,
    },
  ],
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
})
