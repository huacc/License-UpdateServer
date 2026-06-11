"""P4 鉴权与防重放阶段验收测试。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.middleware import register_middlewares
from app.core.exceptions import (
    ActivationCodeInvalidError,
    AdminAuthenticationError,
    InstanceTokenInvalidError,
    RequestReplayError,
    RequestTimeSkewError,
    UpgradeUnauthorizedError,
)
from app.dependencies import ADMIN_SESSION_COOKIE_NAME, current_admin, verify_api_credential
from app.infrastructure.database.models import (
    ActivationCode,
    Admin,
    AdminSession,
    AuditLog,
    Customer,
    DownloadToken,
    Instance,
    InstanceToken,
    License,
    RequestNonce,
    Version,
)
from app.infrastructure.database.session import AsyncSessionLocal
from app.modules.security.admin_auth import hash_admin_password, hash_admin_session_token
from app.modules.security.api_auth import credential_hash
from app.services.admin_auth_service import AdminAuthService
from app.services.api_auth_service import ApiAuthService
from app.settings import Settings


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    return datetime.now(UTC)


def unique_id(prefix: str) -> str:
    """生成测试用短 ID。"""

    return f"{prefix}_{uuid4().hex[:12]}"


async def seed_customer_instance_license(
    session: AsyncSession,
    *,
    suffix: str,
) -> tuple[Customer, Instance, License, Version]:
    """创建对客凭据测试所需的客户、实例、License、版本。"""

    customer = Customer(id=f"cust_{suffix}", name=f"P4客户{suffix}", status="active")
    instance = Instance(id=f"inst_{suffix}", customer_id=customer.id, name=f"P4实例{suffix}", status="active")
    license_row = License(
        id=f"lic_{suffix}",
        customer_id=customer.id,
        instance_id=instance.id,
        edition="trial",
        issued_at=utc_now(),
        expires_at=utc_now() + timedelta(days=30),
        max_users=10,
        features=["auth"],
        machine_fingerprint_hash="9f86d081884c7d6564a1c0c3f9e7b2a5d8c4f6e1b0a3978c2d5e8f1b4a7c0d3e6",
        degradation_policy={"mode": "restricted"},
        signed_payload={"contract_version": "v1"},
        key_id="test-key",
    )
    version = Version(
        id=f"ver_{suffix}",
        version=f"v4.{uuid4().hex[:8]}",
        platform="linux",
        min_upgradable_version="v1.0.0",
        max_upgradable_version="v9.9.9",
        release_sequence=uuid4().int % 1000000000,
        state="published",
    )
    session.add_all([customer, instance, license_row, version])
    await session.flush()
    return customer, instance, license_row, version


async def cleanup_auth_graph(session: AsyncSession, suffix: str) -> None:
    """清理按 suffix 创建的测试数据。"""

    await session.execute(delete(DownloadToken).where(DownloadToken.token_hash.like(f"%{suffix}%")))
    await session.execute(delete(InstanceToken).where(InstanceToken.instance_id == f"inst_{suffix}"))
    await session.execute(delete(ActivationCode).where(ActivationCode.customer_id == f"cust_{suffix}"))
    await session.execute(delete(License).where(License.id == f"lic_{suffix}"))
    await session.execute(delete(Version).where(Version.id == f"ver_{suffix}"))
    await session.execute(delete(Instance).where(Instance.id == f"inst_{suffix}"))
    await session.execute(delete(Customer).where(Customer.id == f"cust_{suffix}"))
    await session.execute(delete(RequestNonce).where(RequestNonce.instance_id == f"inst_{suffix}"))
    await session.flush()


@pytest.mark.asyncio
async def test_admin_login_session_logout_and_password_change() -> None:
    """验证管理员登录、会话、登出、改密后旧会话失效。"""

    username = unique_id("admin")
    settings_obj = Settings(admin_session_ttl_seconds=120, admin_login_max_failed_attempts=5)
    async with AsyncSessionLocal() as session:
        try:
            session.add(Admin(username=username, password_hash=hash_admin_password("old-pass")))
            await session.flush()
            service = AdminAuthService(session, settings_obj)
            login_result = await service.login(username, "old-pass", request_id="req_p4_admin_success")
            principal = await service.validate_session(login_result.session_token)
            stored_session = await session.get(AdminSession, hash_admin_session_token(login_result.session_token))

            assert principal.username == username
            assert stored_session is not None
            assert stored_session.session_hash != login_result.session_token

            await service.logout(login_result.session_token)
            with pytest.raises(AdminAuthenticationError):
                await service.validate_session(login_result.session_token)

            second_login = await service.login(username, "old-pass", request_id="req_p4_admin_second")
            await service.change_password(username, "old-pass", "new-pass")
            with pytest.raises(AdminAuthenticationError):
                await service.validate_session(second_login.session_token)
            with pytest.raises(AdminAuthenticationError):
                await service.login(username, "old-pass", request_id="req_p4_old_password")
            new_login = await service.login(username, "new-pass", request_id="req_p4_new_password")
            assert new_login.username == username
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_admin_failed_login_lockout_and_audit() -> None:
    """验证登录失败限流与失败审计。"""

    username = unique_id("admin_lock")
    request_1 = f"req_p4_bad_1_{uuid4().hex[:8]}"
    request_2 = f"req_p4_bad_2_{uuid4().hex[:8]}"
    settings_obj = Settings(admin_login_max_failed_attempts=2, admin_login_lock_seconds=120)
    async with AsyncSessionLocal() as session:
        try:
            session.add(Admin(username=username, password_hash=hash_admin_password("correct-pass")))
            await session.flush()
            service = AdminAuthService(session, settings_obj)

            with pytest.raises(AdminAuthenticationError):
                await service.login(username, "bad-pass", request_id=request_1)
            with pytest.raises(AdminAuthenticationError):
                await service.login(username, "bad-pass", request_id=request_2)
            with pytest.raises(AdminAuthenticationError):
                await service.login(username, "correct-pass", request_id="req_p4_locked")

            admin = await session.get(Admin, username)
            audit_rows = (
                await session.scalars(select(AuditLog).where(AuditLog.request_id.in_([request_1, request_2])))
            ).all()

            assert admin is not None
            assert admin.failed_attempts == 2
            assert admin.locked_until is not None
            assert len(audit_rows) == 2
            assert all(row.action == "api.auth_failed" and row.result == "failure" for row in audit_rows)
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_admin_expired_session_rejected() -> None:
    """验证过期会话被拒绝。"""

    username = unique_id("admin_expired")
    token = unique_id("session")
    async with AsyncSessionLocal() as session:
        try:
            session.add(Admin(username=username, password_hash=hash_admin_password("pass")))
            session.add(
                AdminSession(
                    session_hash=hash_admin_session_token(token),
                    username=username,
                    issued_at=utc_now() - timedelta(hours=2),
                    expires_at=utc_now() - timedelta(minutes=1),
                )
            )
            service = AdminAuthService(session)

            with pytest.raises(AdminAuthenticationError):
                await service.validate_session(token)
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_api_auth_activation_instance_and_download_tokens() -> None:
    """验证三类对客凭据只比哈希且失败码正确。"""

    suffix = uuid4().hex[:12]
    activation_plain = f"activation-{suffix}"
    instance_plain = f"instance-{suffix}"
    download_plain = f"download-{suffix}"
    async with AsyncSessionLocal() as session:
        try:
            _, instance, license_row, version = await seed_customer_instance_license(session, suffix=suffix)
            session.add_all(
                [
                    ActivationCode(
                        id=f"act_{suffix}",
                        code_hash=credential_hash(activation_plain),
                        customer_id=f"cust_{suffix}",
                        instance_id=instance.id,
                        edition="trial",
                        max_users=10,
                        features=["auth"],
                        validity_days=30,
                        status="unused",
                    ),
                    ActivationCode(
                        id=f"act_used_{suffix}",
                        code_hash=credential_hash(f"used-{suffix}"),
                        customer_id=f"cust_{suffix}",
                        instance_id=instance.id,
                        edition="trial",
                        max_users=10,
                        features=["auth"],
                        validity_days=30,
                        status="used",
                    ),
                    InstanceToken(
                        token_hash=credential_hash(instance_plain),
                        instance_id=instance.id,
                        license_id=license_row.id,
                        status="active",
                    ),
                    InstanceToken(
                        token_hash=credential_hash(f"revoked-{suffix}"),
                        instance_id=instance.id,
                        license_id=license_row.id,
                        status="revoked",
                    ),
                    InstanceToken(
                        token_hash=credential_hash(f"grace-expired-{suffix}"),
                        instance_id=instance.id,
                        license_id=license_row.id,
                        status="grace",
                        expires_at=utc_now() - timedelta(seconds=1),
                    ),
                    DownloadToken(
                        token_hash=credential_hash(download_plain),
                        version_id=version.id,
                        instance_id=instance.id,
                        expires_at=utc_now() + timedelta(hours=1),
                        used=False,
                    ),
                    DownloadToken(
                        token_hash=credential_hash(f"expired-{suffix}"),
                        version_id=version.id,
                        instance_id=instance.id,
                        expires_at=utc_now() - timedelta(seconds=1),
                        used=False,
                    ),
                    DownloadToken(
                        token_hash=credential_hash(f"used-download-{suffix}"),
                        version_id=version.id,
                        instance_id=instance.id,
                        expires_at=utc_now() + timedelta(hours=1),
                        used=True,
                    ),
                ]
            )
            service = ApiAuthService(session)

            activation = await service.verify_activation_code(activation_plain, instance_id=instance.id)
            instance_credential = await service.verify_instance_token_from_authorization(
                f"Bearer {instance_plain}",
                expected_instance_id=instance.id,
                expected_license_id=license_row.id,
            )
            download = await service.verify_download_token(download_plain, expected_instance_id=instance.id)

            assert activation.code_hash == credential_hash(activation_plain)
            assert instance_credential.token_hash == credential_hash(instance_plain)
            assert download.token_hash == credential_hash(download_plain)
            assert activation.code_hash != activation_plain
            assert instance_credential.token_hash != instance_plain
            assert download.token_hash != download_plain

            with pytest.raises(ActivationCodeInvalidError):
                await service.verify_activation_code("missing-code", instance_id=instance.id)
            with pytest.raises(ActivationCodeInvalidError):
                await service.verify_activation_code(f"used-{suffix}", instance_id=instance.id)
            with pytest.raises(ActivationCodeInvalidError):
                await service.verify_activation_code(activation_plain, instance_id="other-instance")
            with pytest.raises(InstanceTokenInvalidError):
                await service.verify_instance_token_from_authorization(None)
            with pytest.raises(InstanceTokenInvalidError):
                await service.verify_instance_token(f"revoked-{suffix}")
            with pytest.raises(InstanceTokenInvalidError):
                await service.verify_instance_token(f"grace-expired-{suffix}")
            with pytest.raises(InstanceTokenInvalidError):
                await service.verify_instance_token(instance_plain, expected_license_id="other-license")
            with pytest.raises(UpgradeUnauthorizedError):
                await service.verify_download_token("missing-download", expected_instance_id=instance.id)
            with pytest.raises(UpgradeUnauthorizedError):
                await service.verify_download_token(f"expired-{suffix}", expected_instance_id=instance.id)
            with pytest.raises(UpgradeUnauthorizedError):
                await service.verify_download_token(f"used-download-{suffix}", expected_instance_id=instance.id)
            with pytest.raises(UpgradeUnauthorizedError):
                await service.verify_download_token(download_plain, expected_instance_id="other-instance")
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_nonce_freshness_replay_cleanup_and_concurrency() -> None:
    """验证 request_time 时偏、重复 nonce、窗口外清理和并发去重。"""

    instance_id = unique_id("inst_nonce")
    settings_obj = Settings(nonce_freshness_window_seconds=300)
    async with AsyncSessionLocal() as session:
        try:
            service = ApiAuthService(session, settings_obj)
            with pytest.raises(RequestTimeSkewError):
                await service.assert_fresh(instance_id, "nonce_skew", utc_now() + timedelta(seconds=600))

            await service.assert_fresh(instance_id, "nonce_once", utc_now())
            with pytest.raises(RequestReplayError):
                await service.assert_fresh(instance_id, "nonce_once", utc_now())

            session.add(RequestNonce(instance_id=instance_id, nonce="nonce_old", seen_at=utc_now() - timedelta(seconds=600)))
            await session.flush()
            refreshed = await service.assert_fresh(instance_id, "nonce_old", utc_now())
            assert refreshed.nonce == "nonce_old"
        finally:
            await session.rollback()

    concurrent_instance_id = unique_id("inst_concurrent")
    concurrent_nonce = unique_id("nonce")

    async def attempt_once() -> str:
        """单个并发 nonce 记忆尝试。"""

        async with AsyncSessionLocal() as task_session:
            task_service = ApiAuthService(task_session, settings_obj)
            try:
                await task_service.assert_fresh(concurrent_instance_id, concurrent_nonce, utc_now())
                await task_session.commit()
                return "success"
            except RequestReplayError:
                await task_session.rollback()
                return "replay"

    results = await asyncio.gather(*[attempt_once() for _ in range(5)])
    async with AsyncSessionLocal() as cleanup_session:
        async with cleanup_session.begin():
            await cleanup_session.execute(delete(RequestNonce).where(RequestNonce.instance_id == concurrent_instance_id))

    assert results.count("success") == 1
    assert results.count("replay") == 4


@pytest.mark.asyncio
async def test_dependency_injection_guards_protected_routes() -> None:
    """验证 current_admin 与 verify_api_credential 依赖闸门生效，健康端点不挂鉴权。"""

    suffix = uuid4().hex[:12]
    admin_username = f"admin_dep_{suffix}"
    admin_session_token = f"admin-session-{suffix}"
    instance_token_plain = f"instance-dep-{suffix}"
    async with AsyncSessionLocal() as session:
        async with session.begin():
            _, instance, license_row, _ = await seed_customer_instance_license(session, suffix=suffix)
            session.add_all(
                [
                    Admin(username=admin_username, password_hash=hash_admin_password("pass")),
                    AdminSession(
                        session_hash=hash_admin_session_token(admin_session_token),
                        username=admin_username,
                        issued_at=utc_now(),
                        expires_at=utc_now() + timedelta(minutes=5),
                    ),
                    InstanceToken(
                        token_hash=credential_hash(instance_token_plain),
                        instance_id=instance.id,
                        license_id=license_row.id,
                        status="active",
                    ),
                ]
            )

    test_app = FastAPI()

    @test_app.get("/admin/api/v1/protected")
    async def protected_admin_route(principal=Depends(current_admin)):
        """管理面受保护测试端点。"""

        return {"username": principal.username}

    @test_app.get("/api/contract/v1/protected")
    async def protected_contract_route(credential=Depends(verify_api_credential)):
        """对客面受保护测试端点。"""

        return {"instance_id": credential.instance_id}

    @test_app.get("/api/contract/v1/health")
    async def open_health_route():
        """不挂鉴权的健康检查测试端点。"""

        return {"status": "ok"}

    register_middlewares(test_app)

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://testserver") as client:
            admin_missing = await client.get("/admin/api/v1/protected")
            client.cookies.set(ADMIN_SESSION_COOKIE_NAME, admin_session_token)
            admin_ok = await client.get("/admin/api/v1/protected")
            api_missing = await client.get("/api/contract/v1/protected")
            api_ok = await client.get("/api/contract/v1/protected", headers={"Authorization": f"Bearer {instance_token_plain}"})
            health_ok = await client.get("/api/contract/v1/health")
    finally:
        async with AsyncSessionLocal() as cleanup_session:
            async with cleanup_session.begin():
                await cleanup_session.execute(delete(AdminSession).where(AdminSession.username == admin_username))
                await cleanup_session.execute(delete(Admin).where(Admin.username == admin_username))
                await cleanup_auth_graph(cleanup_session, suffix)

    assert admin_missing.status_code == 401
    assert admin_missing.json()["errorCode"] == "OPS-0401"
    assert admin_ok.status_code == 200
    assert admin_ok.json()["username"] == admin_username
    assert api_missing.status_code == 401
    assert api_missing.json()["error_code"] == "LIC-1008"
    assert api_ok.status_code == 200
    assert api_ok.json()["instance_id"] == f"inst_{suffix}"
    assert health_ok.status_code == 200
    assert health_ok.json()["status"] == "ok"


def main() -> None:
    """演示 P4 测试文件路径。"""

    print(__file__)


if __name__ == "__main__":
    main()
