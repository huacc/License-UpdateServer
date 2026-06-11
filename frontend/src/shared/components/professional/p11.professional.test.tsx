import { ConfigProvider } from 'antd'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { licenseStates } from '@/shared/types/enums'

import {
  AuditTrailLink,
  DangerConfirmDialog,
  LeaseCountdown,
  LicenseStatusBadge,
  MachineCodeVerifyCard,
  ManifestPanel,
  MaskedSecret,
  ProfessionalComponentsPreview,
  SignatureBadge,
  maskSecretValue,
} from '.'

/** 渲染专业组件测试上下文，补齐 Ant Design 和路由依赖。 */
function renderProfessional(ui: ReactElement) {
  return render(
    <ConfigProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </ConfigProvider>,
  )
}

describe('P11 授权与发布专业组件验收', () => {
  let writeClipboard: ReturnType<typeof vi.fn>

  beforeEach(() => {
    writeClipboard = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: writeClipboard },
    })
  })

  it('七个专业组件均可独立基础渲染', () => {
    renderProfessional(<ProfessionalComponentsPreview />)

    expect(screen.getByLabelText('License 状态：即将到期')).toBeInTheDocument()
    expect(screen.getByText('机器码有效')).toBeInTheDocument()
    expect(screen.getAllByText('Manifest').length).toBeGreaterThan(0)
    expect(screen.getAllByText('已签名').length).toBeGreaterThan(0)
    expect(screen.getByText('查看审计')).toBeInTheDocument()
    expect(screen.getByText(maskSecretValue('mc_live_preview_secret_3a2f'))).toBeInTheDocument()
  })

  it('LicenseStatusBadge 覆盖 UI §6.1 的全部 License 状态', () => {
    const { container } = renderProfessional(
      <div>
        {licenseStates.map((state) => (
          <LicenseStatusBadge key={state} state={state} />
        ))}
      </div>,
    )

    for (const state of licenseStates) {
      expect(container.querySelector(`[data-state="${state}"]`)).not.toBeNull()
    }
  })

  it('ManifestPanel 展示签名、checksum、release_sequence 和数据库迁移检测', () => {
    renderProfessional(
      <ManifestPanel
        channel="stable"
        checks={{ checksum: true, compat: true, signature: true }}
        compatRange={{ max: 'v2.1.x', min: 'v2.1.0' }}
        dbMigration={{ fromSchema: 2, present: true, reversible: false, scriptCount: 2, toSchema: 3 }}
        release_sequence={44}
        sha256="9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
        signature="mock-signature"
        sizeBytes={2048}
        version="v2.2.0"
      />,
    )

    expect(screen.getByText('已签名')).toBeInTheDocument()
    expect(screen.getByText('44')).toBeInTheDocument()
    expect(screen.getByText(/9f86d081884c7d65/)).toBeInTheDocument()
    expect(screen.getByText(/包含 2 个脚本/)).toBeInTheDocument()
  })

  it('危险操作确认框必须精确匹配确认词才允许确认', async () => {
    const user = userEvent.setup()
    const onConfirm = vi.fn()
    renderProfessional(
      <DangerConfirmDialog
        action="revoke_license"
        confirmKeyword="吊销"
        impactText="吊销后实例无法继续续租"
        onConfirm={onConfirm}
        open
        title="吊销 License"
      />,
    )

    const confirmButton = screen.getByRole('button', { name: /确\s*认/ })
    expect(confirmButton).toBeDisabled()

    await user.type(screen.getByLabelText('输入 吊销 继续'), '吊')
    expect(confirmButton).toBeDisabled()

    await user.clear(screen.getByLabelText('输入 吊销 继续'))
    await user.type(screen.getByLabelText('输入 吊销 继续'), '吊销')
    expect(confirmButton).toBeEnabled()
    await user.click(confirmButton)

    await waitFor(() => expect(onConfirm).toHaveBeenCalledTimes(1))
  })

  it('MaskedSecret 不在 DOM 中暴露完整明文，点击复制也不展开', async () => {
    const user = userEvent.setup()
    writeClipboard = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: writeClipboard },
    })
    const secret = 'mc_live_super_secret_token_3a2f'
    const { container } = renderProfessional(<MaskedSecret value={secret} />)

    expect(container.textContent).not.toContain(secret)
    expect(container.innerHTML).not.toContain(secret)
    expect(screen.getByText('mc_live_••••••3a2f')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '复制脱敏凭据' }))
    expect(writeClipboard).toHaveBeenCalledWith(secret)
    expect(container.innerHTML).not.toContain(secret)
  })

  it('机器码、签名、租约和审计追溯组件输出关键状态', () => {
    renderProfessional(
      <div>
        <MachineCodeVerifyCard
          fileName="machine-code.json"
          parse={{
            factorCount: 4,
            fingerprintHash: 'a3f9c21d8e11b004a9f3c21d8e11b004',
            instanceId: 'inst_cmb_prod',
            platform: 'windows',
          }}
          selectedInstanceId="inst_other"
        />
        <SignatureBadge signed={false} />
        <LeaseCountdown
          expiresAt="2026-06-12T02:30:00Z"
          renewIntervalSec={86400}
          trustedServerTime="2026-06-11T02:30:00Z"
        />
        <AuditTrailLink direction="page" objectId="lic_cmb_001" objectType="license" requestId="req_001" />
      </div>,
    )

    expect(screen.getByText('实例不匹配')).toBeInTheDocument()
    expect(screen.getByText('未签名')).toBeInTheDocument()
    expect(screen.getByText('1 天 0 小时 0 分')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '查看审计' })).toHaveAttribute(
      'href',
      '/audits?requestId=req_001&objectType=license&objectId=lic_cmb_001&direction=page',
    )
  })
})
