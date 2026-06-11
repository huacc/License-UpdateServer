import { HttpResponse, http } from 'msw'
import { beforeEach, describe, expect, it } from 'vitest'

import { server } from '@/mocks/server'
import { useAuthStore } from '@/shared/stores/authStore'

import { authApi } from './auth'
import { ApiClientError } from './client'
import { customersApi } from './customers'
import { getApiErrorMessage, uiErrorCodes } from './errorMap'
import { licensesApi } from './licenses'
import { productsApi } from './products'
import { versionsApi } from './versions'

describe('P11 API 客户端封装验收', () => {
  beforeEach(() => {
    window.localStorage.clear()
    window.history.pushState({}, '', '/overview')
    useAuthStore.getState().logout()
  })

  it('通过 MSW 完成登录、分页查询、机器码解析、升级包签名和下载响应解包', async () => {
    const session = await authApi.login({ password: 'ops_password', username: 'ops_admin' })
    const products = await productsApi.list({ page: 1, pageSize: 20 })
    const customers = await customersApi.list({ page: 1, pageSize: 20 })
    const machineCode = await licensesApi.parseMachineCode({
      content: '{"instanceId":"inst_cmb_prod"}',
      fileName: 'machine-code.json',
    })
    const packageResult = await versionsApi.uploadPackage('ver_220', {
      dbMigrationScriptNames: ['002_to_003.sql'],
      fileName: 'MerqFin-v2.2.0.zip',
      sha256: '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08',
      sizeBytes: 1024,
    })
    const download = await licensesApi.download('lic_cmb_001')

    expect(session.sessionToken).toMatch(/^mock_session_/)
    expect(useAuthStore.getState().sessionToken).toBe(session.sessionToken)
    expect(products.items[0].id).toBe('prod_merqfin')
    expect(customers.items[0].id).toBe('cust_cmb')
    expect(machineCode.verdict).toBe('valid')
    expect(machineCode.fingerprintSchemaVersion).toBe('mc-fp-v1')
    expect(packageResult.release_sequence).toBe(44)
    expect(packageResult.dbMigration).toMatchObject({ present: true, reversible: false, scriptCount: 1 })
    expect(download.signedPayload).toHaveProperty('signature', 'mock')
  })

  it('UI §9.6 错误码均有中文提示映射', () => {
    expect(uiErrorCodes.map((code) => [code, getApiErrorMessage(code)])).toEqual([
      ['LIC-0001', 'License 文件格式错误'],
      ['LIC-0002', '机器码不匹配'],
      ['LIC-0003', 'License 已过期'],
      ['OPS-0101', '实例已停用，拒绝签发或续租'],
      ['OPS-0201', '版本已下架'],
      ['SYS-0001', '升级包签名或校验失败'],
    ])
  })

  it('401 响应会清理管理员会话并跳转登录页', async () => {
    useAuthStore.getState().login('ops_admin', 'expired_session')
    server.use(
      http.get('*/admin/api/v1/customers', () =>
        HttpResponse.json(
          {
            errorCode: 'OPS-0401',
            errorMessage: '管理员登录已失效，请重新登录',
            requestId: 'req_401',
            success: false,
          },
          { status: 401 },
        ),
      ),
    )

    await expect(customersApi.list()).rejects.toMatchObject({
      code: 'OPS-0401',
      requestId: 'req_401',
      status: 401,
    } satisfies Partial<ApiClientError>)
    expect(useAuthStore.getState().isAuthenticated).toBe(false)
    expect(window.location.pathname).toBe('/login')
  })
})
