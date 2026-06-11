"""P7 激活与续租服务阶段验收测试。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import delete, select

from app.core.exceptions import (
    ActivationCodeInvalidError,
    InstanceDisabledOrLicenseRevokedError,
    InstanceTokenInvalidError,
    MachineFingerprintMismatchError,
    RequestReplayError,
    ResourceNotFoundError,
)
from app.infrastructure.database.models import ActivationCode, Customer, Instance, InstanceToken, Lease, License, RequestNonce
from app.infrastructure.database.session import AsyncSessionLocal
from app.infrastructure.repositories.instance_token_repository import InstanceTokenRepository
from app.infrastructure.repositories.lease_repository import LeaseRepository
from app.modules.security.api_auth import credential_hash
from app.modules.security.canonical import canonicalize
from app.modules.security.keystore import KeyStore
from app.modules.security.signing import SigningService, base64url_decode_without_padding
from app.services.api_auth_service import ApiAuthService
from app.services.audit_service import AuditContext, AuditQuery, AuditService
from app.services.lease_service import LeaseService, RenewCommand
from app.services.license_service import ActivateLicenseCommand, LicenseService
from app.settings import Settings


TEST_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = TEST_ROOT / ".runtime"
FINGERPRINT = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
FACTOR_HASHES = {"cpu": "9f86d081884c7d65", "mac": "3b8c4f6e1b0a3978"}


def unique_suffix() -> str:
    """生成测试用唯一后缀。"""

    return uuid4().hex[:12]


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    return datetime.now(UTC)


def request_context(name: str) -> AuditContext:
    """生成审计上下文。"""

    return AuditContext(request_id=f"req_p7_{name}_{unique_suffix()}", operator="pytest-api", ip="127.0.0.1")


def write_private_key_file() -> Path:
    """生成测试用 Ed25519 私钥文件。"""

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    key_path = RUNTIME_DIR / f"p7_ed25519_{uuid4().hex}.pem"
    key_bytes = Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path.write_bytes(key_bytes)
    return key_path


def build_signing_service(key_path: Path, key_id: str = "p7-test-key") -> tuple[SigningService, str]:
    """创建测试签名服务和公钥。"""

    keystore = KeyStore(private_key_path=key_path, key_id=key_id)
    return SigningService(keystore), keystore.public_key_pem()


def verify_signed_payload(signed_payload: dict[str, object], public_key_pem: str) -> None:
    """按契约 canonical 规则验签。"""

    public_key = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
    signature = base64url_decode_without_padding(str(signed_payload["signature"]))
    public_key.verify(signature, canonicalize(signed_payload))


async def seed_activation_graph(
    session,
    *,
    suffix: str,
    activation_plain: str,
    machine_fingerprint_hash: str | None = FINGERPRINT,
    instance_status: str = "active",
) -> tuple[Customer, Instance, ActivationCode]:
    """创建激活测试所需客户、实例和授权码。"""

    customer = Customer(id=f"cust_p7_{suffix}", name=f"P7客户{suffix}", status="active")
    instance = Instance(
        id=f"inst_p7_{suffix}",
        customer_id=customer.id,
        name=f"P7实例{suffix}",
        status=instance_status,
        environment="prod",
        machine_fingerprint_hash=machine_fingerprint_hash,
    )
    activation_code = ActivationCode(
        id=f"act_p7_{suffix}",
        code_hash=credential_hash(activation_plain),
        customer_id=customer.id,
        instance_id=instance.id,
        edition="enterprise",
        max_users=50,
        features=["advanced_model", "batch_translation"],
        validity_days=30,
        status="unused",
    )
    session.add_all([customer, instance, activation_code])
    await session.flush()
    return customer, instance, activation_code


def activation_command(activation_code: str, instance_id: str, *, nonce: str | None = None) -> ActivateLicenseCommand:
    """构造在线激活命令。"""

    return ActivateLicenseCommand(
        activation_code=activation_code,
        instance_id=instance_id,
        machine_fingerprint_hash=FINGERPRINT,
        fingerprint_schema_version="1",
        factor_hashes=dict(FACTOR_HASHES),
        platform="windows",
        app_version="v2.0.1",
        nonce=nonce or f"nonce_{unique_suffix()}",
        request_time=utc_now(),
    )


async def cleanup_suffix(session, suffix: str) -> None:
    """清理已提交的并发测试数据。"""

    customer_id = f"cust_p7_{suffix}"
    instance_id = f"inst_p7_{suffix}"
    license_ids = [row.id for row in (await session.scalars(select(License).where(License.instance_id == instance_id))).all()]
    if license_ids:
        await session.execute(delete(Lease).where(Lease.license_id.in_(license_ids)))
        await session.execute(delete(InstanceToken).where(InstanceToken.license_id.in_(license_ids)))
        await session.execute(delete(License).where(License.id.in_(license_ids)))
    await session.execute(delete(RequestNonce).where(RequestNonce.instance_id == instance_id))
    await session.execute(delete(ActivationCode).where(ActivationCode.customer_id == customer_id))
    await session.execute(delete(Instance).where(Instance.id == instance_id))
    await session.execute(delete(Customer).where(Customer.id == customer_id))
    await session.flush()


@pytest.mark.asyncio
async def test_activation_issues_license_token_and_first_lease() -> None:
    """验证正常激活、token 只存哈希和首租约响应。"""

    key_path = write_private_key_file()
    try:
        signing_service, public_key_pem = build_signing_service(key_path)
        suffix = unique_suffix()
        activation_plain = f"activation-{suffix}"
        async with AsyncSessionLocal() as session:
            try:
                _, instance, activation_row = await seed_activation_graph(session, suffix=suffix, activation_plain=activation_plain)
                result = await LicenseService(session, signing_service=signing_service).activate(
                    activation_command(activation_plain, instance.id),
                    context=request_context("activate_success"),
                )
                verify_signed_payload(result.signed_payload, public_key_pem)
                token_hash = credential_hash(result.instance_token)
                stored_token = await session.get(InstanceToken, token_hash)
                plaintext_token_row = await session.get(InstanceToken, result.instance_token)
                consumed_code = await session.get(ActivationCode, activation_row.id)
                audit_rows = await AuditService(session).search(AuditQuery(license_id=result.license.id))

                activation_status = result.status
                lease_version = result.lease.lease_version
                lease_license_id = result.lease.license_id
                token_length = len(result.instance_token)
                stored_token_status = stored_token.status if stored_token else None
                code_status = consumed_code.status if consumed_code else None
                audit_actions = {row.action for row in audit_rows}
                await session.rollback()

                assert activation_status == "activated"
                assert lease_version == 1
                assert lease_license_id == result.license.id
                assert token_length >= 43
                assert stored_token_status == "active"
                assert plaintext_token_row is None
                assert code_status == "used"
                assert "license.activate" in audit_actions
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_activation_code_cas_concurrent_only_one_success() -> None:
    """验证激活码 CAS 并发只有一次成功。"""

    key_path = write_private_key_file()
    suffix = f"cas_{unique_suffix()}"
    activation_plain = f"activation-{suffix}"
    try:
        async with AsyncSessionLocal() as setup_session:
            async with setup_session.begin():
                _, instance, _ = await seed_activation_graph(setup_session, suffix=suffix, activation_plain=activation_plain)
                instance_id = instance.id

        async def attempt(index: int) -> str:
            """单个并发激活尝试。"""

            async with AsyncSessionLocal() as task_session:
                signing_service, _ = build_signing_service(key_path, key_id=f"p7-cas-key-{index}")
                service = LicenseService(task_session, signing_service=signing_service)
                try:
                    await service.activate(
                        activation_command(activation_plain, instance_id, nonce=f"nonce_cas_{index}_{suffix}"),
                        context=request_context(f"cas_{index}"),
                    )
                    await task_session.commit()
                    return "success"
                except ActivationCodeInvalidError:
                    await task_session.rollback()
                    return "invalid"

        results = await asyncio.gather(*[attempt(index) for index in range(5)])
        async with AsyncSessionLocal() as check_session:
            code = await check_session.scalar(select(ActivationCode).where(ActivationCode.id == f"act_p7_{suffix}"))
            token_count = len((await check_session.scalars(select(InstanceToken).where(InstanceToken.instance_id == instance_id))).all())
            await cleanup_suffix(check_session, suffix)
            await check_session.commit()

        assert results.count("success") == 1
        assert results.count("invalid") == 4
        assert code is not None and code.status == "used"
        assert token_count == 1
    finally:
        key_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_activation_rejects_fingerprint_disabled_and_replay() -> None:
    """验证指纹不匹配、停用护栏和激活重放拒绝。"""

    key_path = write_private_key_file()
    try:
        signing_service, _ = build_signing_service(key_path)
        suffix = unique_suffix()
        activation_plain = f"activation-{suffix}"
        async with AsyncSessionLocal() as session:
            try:
                _, instance, _ = await seed_activation_graph(session, suffix=suffix, activation_plain=activation_plain)
                service = LicenseService(session, signing_service=signing_service)
                bad_fingerprint_command = activation_command(activation_plain, instance.id, nonce=f"nonce_bad_fp_{suffix}")
                bad_fingerprint_command = ActivateLicenseCommand(
                    **{**bad_fingerprint_command.__dict__, "machine_fingerprint_hash": "a" * 64}
                )
                with pytest.raises(MachineFingerprintMismatchError) as fingerprint_error:
                    await service.activate(bad_fingerprint_command, context=request_context("bad_fingerprint"))

                instance.status = "disabled"
                await session.flush()
                with pytest.raises(InstanceDisabledOrLicenseRevokedError) as disabled_error:
                    await service.activate(
                        activation_command(activation_plain, instance.id, nonce=f"nonce_disabled_{suffix}"),
                        context=request_context("disabled"),
                    )

                instance.status = "active"
                await session.flush()
                replay_nonce = f"nonce_replay_{suffix}"
                await service.activate(activation_command(activation_plain, instance.id, nonce=replay_nonce), context=request_context("replay_first"))
                with pytest.raises(RequestReplayError):
                    await service.activate(activation_command(activation_plain, instance.id, nonce=replay_nonce), context=request_context("replay_second"))
                await session.rollback()

                assert fingerprint_error.value.error_code == "LIC-1002"
                assert disabled_error.value.error_code == "LIC-1003"
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_instance_token_rotate_revoke_reset_and_unified_invalid_error() -> None:
    """验证 instance_token 轮换、吊销、重置和 LIC-1008 统一失败。"""

    key_path = write_private_key_file()
    try:
        signing_service, _ = build_signing_service(key_path)
        suffix = unique_suffix()
        activation_plain = f"activation-{suffix}"
        async with AsyncSessionLocal() as session:
            try:
                _, instance, _ = await seed_activation_graph(session, suffix=suffix, activation_plain=activation_plain)
                license_service = LicenseService(session, signing_service=signing_service)
                activation = await license_service.activate(
                    activation_command(activation_plain, instance.id, nonce=f"nonce_token_first_{suffix}"),
                    context=request_context("token_first"),
                )
                api_auth = ApiAuthService(session, Settings(instance_token_grace_seconds=1))
                old_hash = credential_hash(activation.instance_token)
                next_token = await api_auth.rotate_instance_token(
                    current_token_hash=old_hash,
                    instance_id=instance.id,
                    license_id=activation.license.id,
                    context=request_context("rotate"),
                )
                old_record = await session.get(InstanceToken, old_hash)
                new_record = await session.get(InstanceToken, credential_hash(next_token))
                old_credential = await api_auth.verify_instance_token(activation.instance_token, expected_instance_id=instance.id, expected_license_id=activation.license.id)
                old_status_after_rotate = old_record.status if old_record else None
                new_status_after_rotate = new_record.status if new_record else None
                old_record.expires_at = utc_now() - timedelta(seconds=1)
                await session.flush()
                with pytest.raises(InstanceTokenInvalidError) as expired_grace_error:
                    await api_auth.verify_instance_token(activation.instance_token, expected_instance_id=instance.id, expected_license_id=activation.license.id)

                revoked_count = await api_auth.revoke_instance_tokens(instance.id)
                with pytest.raises(InstanceTokenInvalidError) as revoked_error:
                    await api_auth.verify_instance_token(next_token, expected_instance_id=instance.id, expected_license_id=activation.license.id)

                reset_code = await api_auth.reset_activation_code(activation_plain, instance_id=instance.id, context=request_context("reset"))
                reset_status_before_reactivation = reset_code.status
                second_activation = await license_service.activate(
                    activation_command(activation_plain, instance.id, nonce=f"nonce_token_second_{suffix}"),
                    context=request_context("token_second"),
                )
                audit_rows = await AuditService(session).search(AuditQuery(instance_id=instance.id))

                new_status_after_revoke = new_record.status if new_record else None
                old_credential_status = old_credential.status
                reset_status = reset_code.status
                second_token_hash_exists = await session.get(InstanceToken, credential_hash(second_activation.instance_token)) is not None
                audit_actions = {row.action for row in audit_rows}
                await session.rollback()

                assert next_token != activation.instance_token
                assert old_status_after_rotate == "grace"
                assert new_status_after_rotate == "active"
                assert new_status_after_revoke == "revoked"
                assert old_credential_status == "grace"
                assert expired_grace_error.value.error_code == "LIC-1008"
                assert revoked_error.value.error_code == "LIC-1008"
                assert revoked_count >= 1
                assert reset_status_before_reactivation == "unused"
                assert reset_status == "used"
                assert second_activation.instance_token != activation.instance_token
                assert second_token_hash_exists is True
                assert {"license.token_rotate", "license.token_reset"} <= audit_actions
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_lease_renew_does_not_modify_expires_at_rotation_replay_and_revoked_status() -> None:
    """验证续租不改 expires_at、server_time 单调、轮换、重放和吊销感知。"""

    key_path = write_private_key_file()
    try:
        signing_service, _ = build_signing_service(key_path)
        suffix = unique_suffix()
        activation_plain = f"activation-{suffix}"
        async with AsyncSessionLocal() as session:
            try:
                _, instance, _ = await seed_activation_graph(session, suffix=suffix, activation_plain=activation_plain)
                license_service = LicenseService(session, signing_service=signing_service)
                activation = await license_service.activate(
                    activation_command(activation_plain, instance.id, nonce=f"nonce_lease_activation_{suffix}"),
                    context=request_context("lease_activation"),
                )
                original_expires_at = activation.license.expires_at
                lease_service = LeaseService(session)
                first_renew = await lease_service.renew(
                    RenewCommand(
                        authorization=f"Bearer {activation.instance_token}",
                        instance_id=instance.id,
                        license_id=activation.license.id,
                        machine_fingerprint_hash=FINGERPRINT,
                        nonce=f"nonce_renew_first_{suffix}",
                        request_time=utc_now(),
                        current_lease_id=activation.lease.id,
                        app_version="v2.0.2",
                    ),
                    context=request_context("renew_first"),
                )
                with pytest.raises(RequestReplayError):
                    await lease_service.renew(
                        RenewCommand(
                            authorization=f"Bearer {activation.instance_token}",
                            instance_id=instance.id,
                            license_id=activation.license.id,
                            machine_fingerprint_hash=FINGERPRINT,
                            nonce=f"nonce_renew_first_{suffix}",
                            request_time=utc_now(),
                            current_lease_id=activation.lease.id,
                        ),
                        context=request_context("renew_replay"),
                    )

                future_server_time = utc_now() + timedelta(seconds=30)
                first_renew.lease.server_time = future_server_time
                await session.flush()
                second_renew = await lease_service.renew(
                    RenewCommand(
                        authorization=f"Bearer {activation.instance_token}",
                        instance_id=instance.id,
                        license_id=activation.license.id,
                        machine_fingerprint_hash=FINGERPRINT,
                        nonce=f"nonce_renew_second_{suffix}",
                        request_time=utc_now(),
                        current_lease_id=first_renew.lease.id,
                        rotate_token=True,
                    ),
                    context=request_context("renew_second"),
                )
                await license_service.revoke(activation.license.id, "P7吊销续租测试", context=request_context("renew_revoke"))
                revoked_renew = await lease_service.renew(
                    RenewCommand(
                        authorization=f"Bearer {activation.instance_token}",
                        instance_id=instance.id,
                        license_id=activation.license.id,
                        machine_fingerprint_hash=FINGERPRINT,
                        nonce=f"nonce_renew_revoked_{suffix}",
                        request_time=utc_now(),
                        current_lease_id=second_renew.lease.id,
                    ),
                    context=request_context("renew_revoked"),
                )
                refreshed_license = await session.get(License, activation.license.id)
                next_token_record = await session.get(InstanceToken, credential_hash(second_renew.next_instance_token))
                old_token_record = await session.get(InstanceToken, credential_hash(activation.instance_token))

                first_status = first_renew.status
                first_version = first_renew.lease.lease_version if first_renew.lease else None
                second_server_time = second_renew.server_time
                next_token_present = second_renew.next_instance_token is not None
                old_token_status = old_token_record.status if old_token_record else None
                next_token_status = next_token_record.status if next_token_record else None
                license_expires_after_renew = refreshed_license.expires_at if refreshed_license else None
                revoked_status = revoked_renew.status
                await session.rollback()

                assert first_status == "active"
                assert first_version == 2
                assert license_expires_after_renew == original_expires_at
                assert second_server_time == future_server_time
                assert next_token_present is True
                assert old_token_status == "revoked"
                assert next_token_status == "revoked"
                assert revoked_status == "revoked"
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_concurrent_lease_renew_keeps_single_next_version() -> None:
    """验证并发续租只产生一个下一版本，其余返回当前最新租约。"""

    key_path = write_private_key_file()
    suffix = f"lease_con_{unique_suffix()}"
    activation_plain = f"activation-{suffix}"
    try:
        async with AsyncSessionLocal() as setup_session:
            async with setup_session.begin():
                _, instance, _ = await seed_activation_graph(setup_session, suffix=suffix, activation_plain=activation_plain)
                instance_id = instance.id
                signing_service, _ = build_signing_service(key_path, key_id="p7-concurrency-setup")
                activation = await LicenseService(setup_session, signing_service=signing_service).activate(
                    activation_command(activation_plain, instance_id, nonce=f"nonce_setup_{suffix}"),
                    context=request_context("concurrency_setup"),
                )
                token = activation.instance_token
                license_id = activation.license.id
                first_lease_id = activation.lease.id

        async def renew_once(index: int) -> int:
            """单次并发续租。"""

            async with AsyncSessionLocal() as task_session:
                try:
                    result = await LeaseService(task_session).renew(
                        RenewCommand(
                            authorization=f"Bearer {token}",
                            instance_id=instance_id,
                            license_id=license_id,
                            machine_fingerprint_hash=FINGERPRINT,
                            nonce=f"nonce_concurrent_renew_{index}_{suffix}",
                            request_time=utc_now(),
                            current_lease_id=first_lease_id,
                        ),
                        context=request_context(f"concurrent_renew_{index}"),
                    )
                    await task_session.commit()
                    return result.lease.lease_version if result.lease else -1
                except Exception:
                    await task_session.rollback()
                    raise

        versions_returned = await asyncio.gather(*[renew_once(index) for index in range(5)])
        async with AsyncSessionLocal() as check_session:
            leases = (await check_session.scalars(select(Lease).where(Lease.license_id == license_id).order_by(Lease.lease_version))).all()
            lease_versions = [lease.lease_version for lease in leases]
            await cleanup_suffix(check_session, suffix)
            await check_session.commit()

        assert versions_returned == [2, 2, 2, 2, 2]
        assert lease_versions == [1, 2]
    finally:
        key_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_lease_terminal_invalid_and_reset_failure_branches() -> None:
    """验证续租终态、无效 Bearer、缺失 License 和重置失败分支。"""

    key_path = write_private_key_file()
    try:
        signing_service, _ = build_signing_service(key_path)
        suffix = unique_suffix()
        activation_plain = f"activation-{suffix}"
        async with AsyncSessionLocal() as session:
            try:
                _, instance, _ = await seed_activation_graph(session, suffix=suffix, activation_plain=activation_plain)
                activation = await LicenseService(session, signing_service=signing_service).activate(
                    activation_command(activation_plain, instance.id, nonce=f"nonce_terminal_activation_{suffix}"),
                    context=request_context("terminal_activation"),
                )
                lease_service = LeaseService(session)

                with pytest.raises(ResourceNotFoundError):
                    await lease_service.open_first_lease(f"missing_license_{suffix}", instance.id, utc_now())
                with pytest.raises(InstanceTokenInvalidError) as missing_bearer_error:
                    await lease_service.renew(
                        RenewCommand(
                            authorization=None,
                            instance_id=instance.id,
                            license_id=activation.license.id,
                            machine_fingerprint_hash=FINGERPRINT,
                            nonce=f"nonce_missing_bearer_{suffix}",
                            request_time=utc_now(),
                            current_lease_id=activation.lease.id,
                        ),
                        context=request_context("missing_bearer"),
                    )
                with pytest.raises(InstanceTokenInvalidError) as missing_token_error:
                    await lease_service.renew(
                        RenewCommand(
                            authorization=f"Bearer missing-token-{suffix}",
                            instance_id=instance.id,
                            license_id=activation.license.id,
                            machine_fingerprint_hash=FINGERPRINT,
                            nonce=f"nonce_missing_token_{suffix}",
                            request_time=utc_now(),
                            current_lease_id=activation.lease.id,
                        ),
                        context=request_context("missing_token"),
                    )

                with pytest.raises(InstanceTokenInvalidError) as mismatch_error:
                    await ApiAuthService(session).verify_instance_token(
                        activation.instance_token,
                        expected_instance_id=f"other_instance_{suffix}",
                        expected_license_id=activation.license.id,
                    )
                with pytest.raises(ActivationCodeInvalidError):
                    await ApiAuthService(session).reset_activation_code(
                        f"missing-activation-{suffix}",
                        instance_id=instance.id,
                        context=request_context("reset_missing"),
                    )
                missing_grace = await InstanceTokenRepository(session).mark_grace(
                    f"missing-token-hash-{suffix}",
                    expires_at=utc_now() + timedelta(seconds=10),
                )

                activation.license.expires_at = utc_now() - timedelta(seconds=1)
                await session.flush()
                expired_renew = await lease_service.renew(
                    RenewCommand(
                        authorization=f"Bearer {activation.instance_token}",
                        instance_id=instance.id,
                        license_id=activation.license.id,
                        machine_fingerprint_hash=FINGERPRINT,
                        nonce=f"nonce_expired_renew_{suffix}",
                        request_time=utc_now(),
                        current_lease_id=activation.lease.id,
                    ),
                    context=request_context("expired_renew"),
                )
                await session.rollback()

                assert missing_bearer_error.value.error_code == "LIC-1008"
                assert missing_token_error.value.error_code == "LIC-1008"
                assert mismatch_error.value.error_code == "LIC-1008"
                assert missing_grace is None
                assert expired_renew.status == "expired"
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_lease_repository_unique_conflict_returns_current_lease() -> None:
    """验证租约版本唯一约束冲突时返回当前租约，避免并发生成重复版本。"""

    key_path = write_private_key_file()
    try:
        signing_service, _ = build_signing_service(key_path)
        suffix = unique_suffix()
        activation_plain = f"activation-{suffix}"
        async with AsyncSessionLocal() as session:
            try:
                _, instance, _ = await seed_activation_graph(session, suffix=suffix, activation_plain=activation_plain)
                activation = await LicenseService(session, signing_service=signing_service).activate(
                    activation_command(activation_plain, instance.id, nonce=f"nonce_unique_activation_{suffix}"),
                    context=request_context("unique_activation"),
                )
                now = utc_now()
                current = await LeaseRepository(session).create_next_or_current(
                    lease_id=f"lease_conflict_{unique_suffix()}",
                    license_id=activation.license.id,
                    instance_id=instance.id,
                    lease_version=1,
                    issued_at=now,
                    lease_expires_at=now + timedelta(hours=1),
                    server_time=now,
                )
                await session.rollback()

                assert current.id == activation.lease.id
                assert current.lease_version == 1
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)


def main() -> None:
    """演示 P7 测试文件路径。"""

    print(__file__)


if __name__ == "__main__":
    main()
