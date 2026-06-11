"""P6 License 签发与机器码阶段验收测试。"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.core.exceptions import ContractPayloadInvalidError, ResourceNotFoundError
from app.domain.rules.degradation_rules import DegradationInput, evaluate_degradation
from app.domain.rules.license_state_rules import LicenseStateInput, compute_license_state
from app.domain.value_objects.business_scope import DEFAULT_PRODUCT_ID
from app.domain.value_objects.degradation_policy import DegradationLevel, DegradationMode, DegradationPolicy, degradation_policy_fields
from app.domain.value_objects.license_state import LicenseState, license_state_values
from app.domain.value_objects.version_no import VersionNo
from app.infrastructure.database.models import Customer, Instance, InstanceToken
from app.infrastructure.database.session import AsyncSessionLocal
from app.infrastructure.repositories.instance_token_repository import InstanceTokenRepository
from app.infrastructure.repositories.license_repository import LicenseRepository
from app.modules.machinecode.parser import MachineCode
from app.modules.security.canonical import canonicalize
from app.modules.security.keystore import KeyStore
from app.modules.security.signing import SigningService, base64url_decode_without_padding
from app.services.audit_service import AuditContext, AuditQuery, AuditService
from app.services.license_service import IssueLicenseCommand, LicenseService, OfflineIssueLicenseCommand
from app.services.machine_code_service import MachineCodeService


TEST_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = TEST_ROOT / ".runtime"
FINGERPRINT = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"


def unique_suffix() -> str:
    """生成测试用唯一后缀。"""

    return uuid4().hex[:12]


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    return datetime.now(UTC)


def request_context(name: str) -> AuditContext:
    """生成审计上下文。"""

    return AuditContext(request_id=f"req_p6_{name}_{unique_suffix()}", operator="pytest-admin", ip="127.0.0.1")


def write_private_key_file() -> Path:
    """生成测试用 Ed25519 私钥文件。"""

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    key_path = RUNTIME_DIR / f"p6_ed25519_{uuid4().hex}.pem"
    key_bytes = Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path.write_bytes(key_bytes)
    return key_path


def build_signing_service(key_path: Path, key_id: str = "p6-test-key") -> tuple[SigningService, str]:
    """创建测试签名服务并返回公钥。"""

    keystore = KeyStore(private_key_path=key_path, key_id=key_id)
    return SigningService(keystore), keystore.public_key_pem()


def verify_signed_payload(signed_payload: dict[str, object], public_key_pem: str) -> None:
    """按契约 canonical 规则验签。"""

    public_key = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
    signature = base64url_decode_without_padding(str(signed_payload["signature"]))
    public_key.verify(signature, canonicalize(signed_payload))


def sample_machine_code(instance_id: str) -> dict[str, object]:
    """构造合法机器码。"""

    return {
        "contract_version": "v1",
        "fingerprint_schema_version": "1",
        "instance_id": instance_id,
        "machine_fingerprint_hash": FINGERPRINT,
        "fingerprint_factors": ["cpu", "mac", "board", "os"],
        "factor_hashes": {
            "cpu": "9f86d081884c7d65",
            "mac": "3b8c4f6e1b0a3978",
            "board": "2d5e8f1b4a7c0d3e",
            "os": "a1c0c3f9e7b2a5d8",
        },
        "platform": "windows",
        "generated_at": "2026-06-09T12:00:00Z",
        "app_version": "v2.0.1",
    }


async def seed_customer_instance(
    session,
    *,
    suffix: str,
    machine_fingerprint_hash: str | None = FINGERPRINT,
) -> tuple[Customer, Instance]:
    """创建 P6 测试客户和实例。"""

    customer = Customer(id=f"cust_p6_{suffix}", name=f"P6客户{suffix}", status="active")
    instance = Instance(
        id=f"inst_p6_{suffix}",
        customer_id=customer.id,
        name=f"P6实例{suffix}",
        status="active",
        environment="prod",
        machine_fingerprint_hash=machine_fingerprint_hash,
    )
    session.add_all([customer, instance])
    await session.flush()
    return customer, instance


def test_license_state_and_degradation_rules_have_no_locked_state() -> None:
    """验证状态机、降级规则和无 locked 态。"""

    now = utc_now()
    policy = DegradationPolicy.online_default()
    assert license_state_values() == {"issued", "valid", "expiring_soon", "expired", "revoked"}
    assert "locked" not in license_state_values()
    assert degradation_policy_fields() == {
        "mode",
        "expiring_soon_days",
        "grace_max_concurrency",
        "grace_daily_translation_limit",
        "restricted_on_grace_end",
    }

    assert compute_license_state(LicenseStateInput(issued_at=now + timedelta(minutes=1), expires_at=now + timedelta(days=30)), now) == LicenseState.ISSUED
    assert compute_license_state(LicenseStateInput(issued_at=now, expires_at=now + timedelta(days=30), degradation_policy=policy), now) == LicenseState.VALID
    assert compute_license_state(LicenseStateInput(issued_at=now, expires_at=now + timedelta(days=1), degradation_policy=policy), now) == LicenseState.EXPIRING_SOON
    assert compute_license_state(LicenseStateInput(issued_at=now - timedelta(days=30), expires_at=now - timedelta(seconds=1)), now) == LicenseState.EXPIRED
    assert compute_license_state(LicenseStateInput(issued_at=now, expires_at=now + timedelta(days=30), state="revoked"), now) == LicenseState.REVOKED

    offline_policy = DegradationPolicy.offline_default()
    online_grace_input = DegradationInput(
        policy=policy,
        now=now + timedelta(days=8),
        expires_at=now + timedelta(days=30),
        lease_deadline=now + timedelta(days=7),
        lease_failed=True,
    )
    assert evaluate_degradation(DegradationInput(policy=policy, now=now, expires_at=now + timedelta(days=30), lease_deadline=now + timedelta(days=20))) == DegradationLevel.VALID
    assert evaluate_degradation(DegradationInput(policy=policy, now=now, expires_at=now + timedelta(days=30), lease_deadline=now + timedelta(days=1))) == DegradationLevel.EXPIRING_SOON
    assert evaluate_degradation(online_grace_input) == DegradationLevel.LEASE_GRACE
    assert evaluate_degradation(DegradationInput(policy=offline_policy, now=now + timedelta(days=15), expires_at=now, grace_period_hours=1)) == DegradationLevel.RESTRICTED
    assert evaluate_degradation(DegradationInput(policy=offline_policy, now=now + timedelta(minutes=1), expires_at=now, grace_period_hours=1)) == DegradationLevel.LEASE_GRACE
    assert "locked" not in {level.value for level in DegradationLevel}
    assert DegradationPolicy.from_dict({"mode": DegradationMode.OFFLINE.value}).to_dict()["mode"] == "offline"
    assert VersionNo.parse("v1.2.3").major == 1
    with pytest.raises(ContractPayloadInvalidError):
        VersionNo.parse("not-a-version")


def test_machine_code_service_parses_valid_payload_and_rejects_plaintext_or_format_errors() -> None:
    """验证机器码解析、明文检测和格式错误映射。"""

    service = MachineCodeService()
    payload = sample_machine_code("inst_p6_machine")
    parsed = service.parse(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    parsed_from_string = service.parse(json.dumps(payload, ensure_ascii=False))

    assert isinstance(parsed, MachineCode)
    assert parsed.instance_id == "inst_p6_machine"
    assert parsed.machine_fingerprint_hash == FINGERPRINT
    assert parsed.factor_hashes == payload["factor_hashes"]
    assert parsed.fingerprint_schema_version == "1"
    assert parsed.platform == "windows"
    assert parsed.to_dict()["generated_at"] == "2026-06-09T12:00:00Z"
    assert parsed_from_string.instance_id == "inst_p6_machine"

    plaintext_payload = sample_machine_code("inst_p6_plaintext")
    plaintext_payload["factor_hashes"] = {
        "cpu": "9f86d081884c7d65",
        "mac": "AA:BB:CC:DD:EE:FF",
        "board": "2d5e8f1b4a7c0d3e",
        "os": "a1c0c3f9e7b2a5d8",
    }
    with pytest.raises(ContractPayloadInvalidError) as plaintext_error:
        service.parse(plaintext_payload)
    assert plaintext_error.value.error_code == "LIC-1007"

    bad_payload = sample_machine_code("inst_p6_bad")
    bad_payload["machine_fingerprint_hash"] = FINGERPRINT.upper()
    with pytest.raises(ContractPayloadInvalidError) as bad_error:
        service.parse(bad_payload)
    assert bad_error.value.error_code == "LIC-1007"

    with pytest.raises(ContractPayloadInvalidError):
        service.parse(b"{not-json")

    bad_platform_payload = sample_machine_code("inst_p6_platform")
    bad_platform_payload["platform"] = "darwin"
    with pytest.raises(ContractPayloadInvalidError):
        service.parse(bad_platform_payload)


@pytest.mark.asyncio
async def test_license_service_online_offline_issue_revoke_and_signature_roundtrip() -> None:
    """验证在线/离线签发、验签、篡改失败、吊销和审计。"""

    key_path = write_private_key_file()
    try:
        signing_service, public_key_pem = build_signing_service(key_path)
        suffix = unique_suffix()
        async with AsyncSessionLocal() as session:
            try:
                online_customer, online_instance = await seed_customer_instance(session, suffix=suffix, machine_fingerprint_hash=FINGERPRINT)
                offline_customer, offline_instance = await seed_customer_instance(
                    session,
                    suffix=f"{suffix}_off",
                    machine_fingerprint_hash=None,
                )
                service = LicenseService(session, signing_service=signing_service)

                online_result = await service.issue(
                    IssueLicenseCommand(
                        customer_id=online_customer.id,
                        instance_id=online_instance.id,
                        edition="enterprise",
                        expires_at=utc_now() + timedelta(days=120),
                        max_users=50,
                        features=["advanced_model", "batch_translation"],
                        factor_hashes={"cpu": "9f86d081884c7d65"},
                    ),
                    context=request_context("online_issue"),
                )
                verify_signed_payload(online_result.signed_payload, public_key_pem)
                tampered = dict(online_result.signed_payload)
                tampered["max_users"] = 999
                with pytest.raises(InvalidSignature):
                    verify_signed_payload(tampered, public_key_pem)

                machine_payload = sample_machine_code(offline_instance.id)
                offline_result = await service.offline_issue(
                    OfflineIssueLicenseCommand(
                        machine_code=machine_payload,
                        edition="standard",
                        expires_at=utc_now() + timedelta(days=90),
                        max_users=20,
                        features=["advanced_model"],
                    ),
                    context=request_context("offline_issue"),
                )
                verify_signed_payload(offline_result.signed_payload, public_key_pem)

                session.add(
                    InstanceToken(
                        token_hash=f"token_{suffix}",
                        instance_id=online_instance.id,
                        license_id=online_result.license.id,
                        status="active",
                    )
                )
                session.add(
                    InstanceToken(
                        token_hash=f"offline_token_{suffix}",
                        instance_id=offline_instance.id,
                        license_id=offline_result.license.id,
                        status="active",
                    )
                )
                await session.flush()
                licenses_for_online_instance = await LicenseRepository(session).list_by_instance(online_instance.id)
                token_repository = InstanceTokenRepository(session)
                stored_token = await token_repository.get_by_token_hash(f"token_{suffix}")
                stored_token_status_before_revoke = stored_token.status if stored_token else None
                revoked_for_offline_license = await token_repository.revoke_for_license(offline_result.license.id, revoked_at=utc_now())
                online_license_state = online_result.license.state
                online_license_key_id = online_result.license.key_id
                online_payload_factor_hashes = online_result.signed_payload["factor_hashes"]
                online_payload_product_id = online_result.signed_payload["product_id"]
                online_license_product_id = online_result.license.product_id
                revoke_result = await service.revoke(online_result.license.id, "P6吊销测试", context=request_context("revoke"))
                download_payload = await service.get_download_payload(offline_result.license.id)
                state_after_revoke = service.compute_state(revoke_result.license, utc_now())
                audit_service = AuditService(session)
                online_audit_rows = await audit_service.search(AuditQuery(license_id=online_result.license.id))
                offline_audit_rows = await audit_service.search(AuditQuery(license_id=offline_result.license.id))
                offline_instance_after_issue = await session.get(Instance, offline_instance.id)

                offline_lease_required = offline_result.license.lease_required
                offline_policy_mode = offline_result.license.degradation_policy["mode"]
                offline_payload_factor_hashes = offline_result.signed_payload["factor_hashes"]
                revoked_state = revoke_result.license.state
                revoked_reason = revoke_result.license.revoke_reason
                revoked_token_count = revoke_result.revoked_token_count
                audit_actions = {row.action for row in online_audit_rows + offline_audit_rows}
                bound_offline_fingerprint = offline_instance_after_issue.machine_fingerprint_hash if offline_instance_after_issue else None
                online_instance_license_ids = {row.id for row in licenses_for_online_instance}
                await session.rollback()

                assert online_license_state == "valid"
                assert online_license_key_id == "p6-test-key"
                assert online_payload_factor_hashes == {"cpu": "9f86d081884c7d65"}
                assert online_payload_product_id == DEFAULT_PRODUCT_ID
                assert online_license_product_id == DEFAULT_PRODUCT_ID
                assert offline_lease_required is False
                assert offline_policy_mode == "offline"
                assert offline_payload_factor_hashes == machine_payload["factor_hashes"]
                assert download_payload["license_id"] == offline_result.license.id
                assert revoked_state == "revoked"
                assert revoked_reason == "P6吊销测试"
                assert revoked_token_count == 1
                assert revoked_for_offline_license == 1
                assert state_after_revoke == LicenseState.REVOKED
                assert {"license.issue", "license.offline_issue", "license.revoke"} <= audit_actions
                assert bound_offline_fingerprint == FINGERPRINT
                assert online_result.license.id in online_instance_license_ids
                assert stored_token_status_before_revoke == "active"
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_license_service_rejects_missing_resources_and_invalid_inputs() -> None:
    """验证签发与吊销错误路径映射。"""

    key_path = write_private_key_file()
    try:
        signing_service, _ = build_signing_service(key_path, key_id="p6-error-key")
        suffix = unique_suffix()
        async with AsyncSessionLocal() as session:
            try:
                customer, instance = await seed_customer_instance(session, suffix=suffix, machine_fingerprint_hash=None)
                service = LicenseService(session, signing_service=signing_service)

                with pytest.raises(ContractPayloadInvalidError):
                    await service.issue(
                        IssueLicenseCommand(
                            customer_id=customer.id,
                            instance_id=instance.id,
                            edition="trial",
                            expires_at=utc_now() + timedelta(days=30),
                            max_users=5,
                            features=["advanced_model"],
                        ),
                        context=request_context("missing_fingerprint"),
                    )
                with pytest.raises(ContractPayloadInvalidError):
                    await service.issue(
                        IssueLicenseCommand(
                            customer_id=customer.id,
                            instance_id=instance.id,
                            edition="unknown",
                            expires_at=utc_now() + timedelta(days=30),
                            max_users=5,
                            features=["advanced_model"],
                            machine_fingerprint_hash=FINGERPRINT,
                        ),
                        context=request_context("bad_edition"),
                    )
                with pytest.raises(ResourceNotFoundError):
                    await service.revoke(f"lic_missing_{suffix}", "missing", context=request_context("missing_revoke"))
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)


def main() -> None:
    """演示 P6 测试文件路径。"""

    print(__file__)


if __name__ == "__main__":
    main()
