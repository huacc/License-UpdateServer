import { describe, expect, it } from 'vitest'

import type { CustomerRecord, InstanceDetailData } from './customer'
import {
  auditResults,
  editions,
  featureFlags,
  instanceCredentialStatuses,
  instanceStates,
  licenseStates,
  releaseChannels,
  signatureStates,
  versionStates,
} from './enums'
import type { LicenseRecord } from './license'
import type { MaskedSecret } from './security'
import type { PackageSignResultDTO, VersionRecord } from './version'

describe('P11 TypeScript 类型定义验收', () => {
  it('UI §6.1 基础枚举值完全对齐', () => {
    expect(editions).toEqual(['trial', 'standard', 'enterprise'])
    expect(licenseStates).toEqual(['issued', 'valid', 'expiring_soon', 'expired', 'revoked', 'inactive', 'leased'])
    expect(instanceStates).toEqual(['active', 'inactive', 'disabled'])
    expect(versionStates).toEqual(['draft', 'processing', 'ready', 'published', 'archived'])
    expect(releaseChannels).toEqual(['stable', 'beta', 'internal'])
    expect(auditResults).toEqual(['success', 'failure'])
    expect(featureFlags).toEqual(['advanced_model', 'batch_translation', 'termbase_export', 'custom_prompt'])
    expect(signatureStates).toEqual(['signed', 'unsigned', 'missing'])
    expect(instanceCredentialStatuses).toEqual(['active', 'grace', 'revoked', 'expired', 'missing'])
  })

  it('客户、实例、License、版本与脱敏字段包含 P11 新增字段', () => {
    const token: MaskedSecret = {
      copyable: true,
      maskedValue: 'inst_••••••3a2f',
      visibleSuffix: '3a2f',
    }
    const customer: CustomerRecord = {
      createdAt: '2026-06-11T02:30:00Z',
      customerType: 'end_customer',
      id: 'cust_cmb',
      instanceCount: 1,
      name: '招商证券',
      parentCustomerId: 'cust_channel_east',
      parentCustomerName: '华东渠道',
      productCount: 1,
      status: 'active',
    }
    const instance: InstanceDetailData = {
      credential: { instanceToken: token, status: 'active' },
      customerId: customer.id,
      customerName: customer.name,
      environment: 'prod',
      fingerprintHash: 'a3f9c21d8e11b004a9f3c21d8e11b004',
      fingerprintSchemaVersion: 'mc-fp-v1',
      id: 'inst_cmb_prod',
      name: '生产实例',
      ownerCustomerId: 'cust_channel_east',
      ownerCustomerName: '华东渠道',
      productId: 'prod_merqfin',
      productName: 'MerqFin',
      status: 'active',
    }
    const license: LicenseRecord = {
      customerId: customer.id,
      customerName: customer.name,
      daysRemaining: 70,
      edition: 'enterprise',
      expiresAt: '2026-08-20T00:00:00Z',
      features: ['advanced_model', 'custom_prompt'],
      instanceId: instance.id,
      instanceName: instance.name,
      issuedAt: '2026-06-11T02:30:00Z',
      leaseRequired: true,
      licenseId: 'lic_cmb_001',
      machineFingerprintHash: instance.fingerprintHash ?? '',
      maxUsers: 100,
      ownerCustomerId: 'cust_channel_east',
      ownerCustomerName: '华东渠道',
      productId: 'prod_merqfin',
      productName: 'MerqFin',
      signatureAlgorithm: 'Ed25519',
      state: 'valid',
    }
    const version: VersionRecord = {
      channel: 'stable',
      compatRange: { max: 'v2.1.x', min: 'v2.1.0' },
      productId: 'prod_merqfin',
      productName: 'MerqFin',
      releaseDate: '2026-06-11T02:30:00Z',
      releaseSequence: 44,
      release_sequence: 44,
      rollbackAllowed: false,
      rollback_allowed: false,
      state: 'draft',
      version: 'v2.2.0',
      versionId: 'ver_220',
    }
    const signResult: PackageSignResultDTO = {
      auditId: 'audit_package',
      checksum: { algorithm: 'SHA-256', value: '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08' },
      dbMigration: { fromSchema: 2, present: true, reversible: false, scriptCount: 1, toSchema: 3 },
      fileSize: 1024,
      manifestSigned: true,
      packageId: 'pkg_ver_220',
      releaseSequence: 44,
      release_sequence: 44,
      signatureAlgorithm: 'Ed25519',
    }

    expect(instance.credential.status).toBe('active')
    expect(instance.fingerprintSchemaVersion).toBe('mc-fp-v1')
    expect(license.signatureAlgorithm).toBe('Ed25519')
    expect(version.release_sequence).toBe(version.releaseSequence)
    expect(version.rollback_allowed).toBe(version.rollbackAllowed)
    expect(signResult.dbMigration.scriptCount).toBe(1)
    expect(token.maskedValue).not.toContain('secret')
  })
})
