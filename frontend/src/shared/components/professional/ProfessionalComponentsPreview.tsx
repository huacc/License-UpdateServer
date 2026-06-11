import { AuditTrailLink } from './AuditTrailLink'
import { DangerConfirmDialog } from './DangerConfirmDialog'
import { LeaseCountdown } from './LeaseCountdown'
import { LicenseStatusBadge } from './LicenseStatusBadge'
import { MachineCodeVerifyCard } from './MachineCodeVerifyCard'
import { ManifestPanel } from './ManifestPanel'
import { MaskedSecret } from './MaskedSecret'
import { SignatureBadge } from './SignatureBadge'

/** P11 专业组件独立预览，用于无页面依赖地验证组件基础渲染。 */
export function ProfessionalComponentsPreview() {
  return (
    <div className="ops-grid">
      <section className="ops-panel ops-span-6">
        <div className="ops-panel-body">
          <LicenseStatusBadge daysRemaining={5} state="expiring_soon" />
          <SignatureBadge algorithm="Ed25519" state="signed" />
          <AuditTrailLink requestId="req_preview" />
          <MaskedSecret value="mc_live_preview_secret_3a2f" />
        </div>
      </section>
      <section className="ops-panel ops-span-6">
        <div className="ops-panel-body">
          <LeaseCountdown
            expiresAt="2026-06-12T02:30:00Z"
            renewIntervalSec={86400}
            trustedServerTime="2026-06-11T02:30:00Z"
          />
        </div>
      </section>
      <section className="ops-panel ops-span-6">
        <div className="ops-panel-body">
          <MachineCodeVerifyCard
            fileName="machine-code.json"
            parse={{
              factorCount: 4,
              fingerprintHash: 'a3f9c21d8e11b004a9f3c21d8e11b004',
              generatedAt: '2026-06-11T02:20:00Z',
              instanceId: 'inst_preview',
              platform: 'windows',
            }}
            selectedInstanceId="inst_preview"
            verdict="valid"
          />
        </div>
      </section>
      <section className="ops-panel ops-span-6">
        <div className="ops-panel-body">
          <ManifestPanel
            channel="stable"
            checks={{ checksum: true, compat: true, signature: true }}
            compatRange={{ max: 'v2.1.x', min: 'v2.1.0' }}
            dbMigration={{ fromSchema: 2, present: true, reversible: false, scriptCount: 1, toSchema: 3 }}
            releaseSequence={44}
            sha256="9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
            signature="mock-signature"
            sizeBytes={1024}
            version="v2.2.0"
          />
        </div>
      </section>
      <DangerConfirmDialog
        action="revoke_license"
        confirmKeyword="吊销"
        impactText="吊销后实例无法继续续租"
        onConfirm={() => undefined}
        open={false}
        title="吊销 License"
      />
    </div>
  )
}
