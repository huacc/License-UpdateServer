"""P8 版本发布与升级分发阶段验收测试。"""

from __future__ import annotations

import shutil
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select

from app.core.exceptions import DowngradeRejectedError, UpgradeUnauthorizedError, VersionArchivedConflictError, VersionIncompatibleError
from app.domain.rules.compatibility_rules import (
    VersionCandidate,
    ensure_release_sequence_allowed,
    ensure_version_compatible,
    find_upgrade,
)
from app.infrastructure.database.models import Customer, DownloadToken, Instance, InstanceToken, License, Version
from app.infrastructure.database.session import AsyncSessionLocal
from app.modules.package.checksum import package_contains_migrations, sha256_path
from app.modules.security.api_auth import credential_hash
from app.modules.security.canonical import canonicalize
from app.modules.security.keystore import KeyStore
from app.modules.security.signing import SigningService, base64url_decode_without_padding
from app.services.audit_service import AuditContext, AuditQuery, AuditService
from app.services.download_service import DownloadGrantCommand, DownloadService
from app.services.update_service import CheckUpdateCommand, UpdateService
from app.services.version_service import AttachPackageCommand, CreateVersionCommand, VersionService
from app.settings import Settings


TEST_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = TEST_ROOT / ".runtime"


def unique_suffix() -> str:
    """生成测试用唯一后缀。"""

    return uuid4().hex[:12]


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    return datetime.now(UTC)


def request_context(name: str) -> AuditContext:
    """生成审计上下文。"""

    return AuditContext(request_id=f"req_p8_{name}_{unique_suffix()}", operator="pytest-admin", ip="127.0.0.1")


def build_settings(suffix: str, *, token_ttl: int = 3600) -> Settings:
    """生成 P8 测试专用配置。"""

    return Settings(
        storage_packages_dir=f"tests/.runtime/p8_packages_{suffix}",
        download_token_ttl_seconds=token_ttl,
    )


def write_private_key_file(suffix: str) -> Path:
    """生成测试用 Ed25519 私钥文件。"""

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    key_path = RUNTIME_DIR / f"p8_ed25519_{suffix}.pem"
    key_bytes = Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path.write_bytes(key_bytes)
    return key_path


def build_signing_service(key_path: Path, key_id: str = "p8-test-key") -> tuple[SigningService, str]:
    """创建测试签名服务与公钥。"""

    keystore = KeyStore(private_key_path=key_path, key_id=key_id)
    return SigningService(keystore), keystore.public_key_pem()


def verify_signed_manifest(signed_manifest: dict[str, object], public_key_pem: str) -> None:
    """按契约 canonical 规则验签 manifest。"""

    public_key = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
    signature = base64url_decode_without_padding(str(signed_manifest["signature"]))
    public_key.verify(signature, canonicalize(signed_manifest))


def make_package_zip(suffix: str, *, with_migrations: bool, migration_body: str = "select 1;") -> Path:
    """创建真实 zip 升级包。"""

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    package_path = RUNTIME_DIR / f"p8_package_{suffix}_{'mig' if with_migrations else 'nomig'}.zip"
    with zipfile.ZipFile(package_path, "w") as archive:
        archive.writestr("app/bin/merqfin.exe", f"binary-{suffix}")
        if with_migrations:
            archive.writestr("migrations/20260601__p8.sql", migration_body)
    return package_path


def cleanup_runtime(suffix: str) -> None:
    """清理 P8 测试生成的运行时文件。"""

    shutil.rmtree(RUNTIME_DIR / f"p8_packages_{suffix}", ignore_errors=True)
    for file_path in RUNTIME_DIR.glob(f"p8_*_{suffix}*"):
        file_path.unlink(missing_ok=True)


async def seed_instance_license_token(
    session,
    *,
    suffix: str,
    token_plain: str,
    features: list[str],
    expires_at: datetime | None = None,
) -> tuple[Customer, Instance, License]:
    """创建检查更新与下载授权所需客户、实例、License 和 instance_token。"""

    customer = Customer(id=f"cust_p8_{suffix}", name=f"P8客户{suffix}", status="active")
    instance = Instance(id=f"inst_p8_{suffix}", customer_id=customer.id, name=f"P8实例{suffix}", status="active")
    license_row = License(
        id=f"lic_p8_{suffix}",
        customer_id=customer.id,
        instance_id=instance.id,
        edition="enterprise",
        issued_at=utc_now() - timedelta(days=1),
        expires_at=expires_at or (utc_now() + timedelta(days=30)),
        max_users=50,
        features=features,
        machine_fingerprint_hash="9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
        degradation_policy={"mode": "online"},
        signed_payload={"contract_version": "v1"},
        key_id="p8-test-key",
    )
    token = InstanceToken(
        token_hash=credential_hash(token_plain),
        instance_id=instance.id,
        license_id=license_row.id,
        status="active",
        issued_at=utc_now(),
    )
    session.add_all([customer, instance, license_row, token])
    await session.flush()
    return customer, instance, license_row


@pytest.mark.asyncio
async def test_compatibility_and_downgrade_rules() -> None:
    """验证版本兼容边界、requires_feature 与 release_sequence 防降级。"""

    ensure_version_compatible("v2.0.1", "v2.0.0", "v2.0.9")
    with pytest.raises(VersionIncompatibleError) as incompatible_error:
        ensure_version_compatible("v1.9.9", "v2.0.0", "v2.0.9")
    with pytest.raises(DowngradeRejectedError) as downgrade_error:
        ensure_release_sequence_allowed(41, 42, rollback_allowed=False)
    ensure_release_sequence_allowed(41, 42, rollback_allowed=True)

    candidates = [
        VersionCandidate("v2.2.0", "published", "stable", "windows", "v2.0.0", "v2.1.9", 44, "advanced_model"),
        VersionCandidate("v2.1.0", "published", "stable", "windows", "v2.0.0", "v2.0.9", 43, None),
    ]
    authorized = find_upgrade(
        current_version="v2.0.1",
        candidates=candidates,
        license_features=["advanced_model"],
        channel="stable",
        platform="windows",
    )
    unauthorized = find_upgrade(
        current_version="v2.0.1",
        candidates=candidates,
        license_features=["base"],
        channel="stable",
        platform="windows",
    )

    assert incompatible_error.value.error_code == "UPG-2002"
    assert downgrade_error.value.error_code == "UPG-2007"
    assert authorized.update_available is True
    assert authorized.candidate.version == "v2.2.0"
    assert unauthorized.update_available is False
    assert unauthorized.reason == "UPG-2003"


@pytest.mark.asyncio
async def test_version_service_lifecycle_manifest_signature_and_sequence() -> None:
    """验证版本状态机、checksum、manifest 签名、发布序号单调和下架审计。"""

    suffix = unique_suffix()
    key_path = write_private_key_file(suffix)
    package_path = make_package_zip(suffix, with_migrations=True)
    changed_package_path = make_package_zip(f"{suffix}_changed", with_migrations=True, migration_body="select 2;")
    settings_obj = build_settings(suffix)
    try:
        signing_service, public_key_pem = build_signing_service(key_path)
        async with AsyncSessionLocal() as session:
            try:
                service = VersionService(session, signing_service=signing_service, settings_obj=settings_obj)
                first = await service.create_version(
                    CreateVersionCommand(
                        version="v8.1.0",
                        platform="windows",
                        min_upgradable_version="v8.0.0",
                        max_upgradable_version="v8.0.9",
                        release_notes="P8首个发布",
                        db_migration={
                            "migrates": True,
                            "from_schema": "20260501",
                            "to_schema": "20260601",
                            "reversible": False,
                            "requires_downtime": True,
                        },
                    ),
                    context=request_context("version_create"),
                )
                ready = await service.attach_package(
                    AttachPackageCommand(version_id=first.id, source=package_path, file_name=package_path.name),
                    context=request_context("version_attach"),
                )
                ready_state = ready.state
                published = await service.publish(ready.id, context=request_context("version_publish"))
                published_state = published.state
                archived = await service.unpublish(published.id, context=request_context("version_unpublish"))
                archived_state = archived.state
                second = await service.create_version(
                    CreateVersionCommand(
                        version="v8.2.0",
                        platform="windows",
                        min_upgradable_version="v8.1.0",
                        max_upgradable_version="v8.1.9",
                    ),
                    context=request_context("version_create_second"),
                )
                audit_rows = await AuditService(session).search(AuditQuery(version_id=first.id))

                saved_path = settings_obj.resolve_backend_path(ready.file_path)
                signed_manifest = dict(ready.signed_manifest)
                checksum = ready.checksum_sha256
                checksum_changed = sha256_path(package_path) != sha256_path(changed_package_path)
                audit_actions = {row.action for row in audit_rows}
                await session.rollback()

                verify_signed_manifest(signed_manifest, public_key_pem)
                assert ready_state == "ready"
                assert published_state == "published"
                assert archived_state == "archived"
                assert second.release_sequence > first.release_sequence
                assert checksum == sha256_path(saved_path)
                assert checksum_changed is True
                assert package_contains_migrations(saved_path) is True
                assert signed_manifest["release_sequence"] == first.release_sequence
                assert signed_manifest["rollback_allowed"] is False
                assert {"version.publish", "version.unpublish"} <= audit_actions
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)
        package_path.unlink(missing_ok=True)
        changed_package_path.unlink(missing_ok=True)
        cleanup_runtime(suffix)


@pytest.mark.asyncio
async def test_version_service_blocks_missing_migrations() -> None:
    """验证声明迁移但包内缺 migrations 时阻止发布。"""

    suffix = unique_suffix()
    key_path = write_private_key_file(suffix)
    package_path = make_package_zip(suffix, with_migrations=False)
    settings_obj = build_settings(suffix)
    try:
        signing_service, _ = build_signing_service(key_path)
        async with AsyncSessionLocal() as session:
            try:
                service = VersionService(session, signing_service=signing_service, settings_obj=settings_obj)
                version_row = await service.create_version(
                    CreateVersionCommand(
                        version="v8.3.0",
                        platform="linux",
                        min_upgradable_version="v8.2.0",
                        max_upgradable_version="v8.2.9",
                        db_migration={"migrates": True, "from_schema": "a", "to_schema": "b"},
                    ),
                    context=request_context("missing_migration_create"),
                )
                with pytest.raises(VersionIncompatibleError) as migration_error:
                    await service.attach_package(
                        AttachPackageCommand(version_id=version_row.id, source=package_path, file_name=package_path.name),
                        context=request_context("missing_migration_attach"),
                    )
                refreshed = await session.get(Version, version_row.id)
                with pytest.raises(VersionArchivedConflictError):
                    await service.publish(version_row.id, context=request_context("missing_migration_publish"))
                await session.rollback()

                assert migration_error.value.error_code == "UPG-2002"
                assert refreshed is not None and refreshed.state == "draft"
                assert refreshed.signed_manifest is None
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)
        package_path.unlink(missing_ok=True)
        cleanup_runtime(suffix)


@pytest.mark.asyncio
async def test_update_service_authorization_compatibility_and_archived_visibility() -> None:
    """验证检查更新的授权、兼容、无更新、过期与下架不可见。"""

    suffix = unique_suffix()
    token_plain = f"instance-token-{suffix}"
    base_sequence = 800000000 + int(suffix[:6], 16)
    async with AsyncSessionLocal() as session:
        try:
            _, instance, license_row = await seed_instance_license_token(
                session,
                suffix=suffix,
                token_plain=token_plain,
                features=["advanced_model"],
            )
            session.add_all(
                [
                    Version(
                        id=f"ver_p8_{suffix}_old",
                        version="v8.0.5",
                        channel="stable",
                        platform="windows",
                        release_notes="旧版本",
                        min_upgradable_version="v7.0.0",
                        max_upgradable_version="v7.9.9",
                        release_sequence=base_sequence,
                        state="published",
                        file_name="old.zip",
                        file_path="storage/packages/old.zip",
                        size=100,
                        checksum_sha256="a" * 64,
                        signed_manifest={"contract_version": "v1"},
                        key_id="p8-test-key",
                    ),
                    Version(
                        id=f"ver_p8_{suffix}_published",
                        version="v8.2.0",
                        channel="stable",
                        platform="windows",
                        release_notes="可升级版本",
                        min_upgradable_version="v8.0.0",
                        max_upgradable_version="v8.1.9",
                        requires_feature="advanced_model",
                        release_sequence=base_sequence + 2,
                        state="published",
                        file_name="new.zip",
                        file_path="storage/packages/new.zip",
                        size=200,
                        checksum_sha256="b" * 64,
                        signed_manifest={"contract_version": "v1"},
                        key_id="p8-test-key",
                    ),
                    Version(
                        id=f"ver_p8_{suffix}_archived",
                        version="v8.3.0",
                        channel="stable",
                        platform="windows",
                        release_notes="已下架版本",
                        min_upgradable_version="v8.0.0",
                        max_upgradable_version="v8.1.9",
                        release_sequence=base_sequence + 3,
                        state="archived",
                        file_name="archived.zip",
                        file_path="storage/packages/archived.zip",
                        size=300,
                        checksum_sha256="c" * 64,
                        signed_manifest={"contract_version": "v1"},
                        key_id="p8-test-key",
                    ),
                ]
            )
            await session.flush()
            service = UpdateService(session)
            update = await service.check(
                CheckUpdateCommand(
                    authorization=f"Bearer {token_plain}",
                    instance_id=instance.id,
                    current_version="v8.1.0",
                    platform="windows",
                    license_status_digest="valid",
                )
            )
            up_to_date = await service.check(
                CheckUpdateCommand(
                    authorization=f"Bearer {token_plain}",
                    instance_id=instance.id,
                    current_version="v8.2.0",
                    platform="windows",
                    license_status_digest="valid",
                )
            )
            license_row.features = ["base"]
            await session.flush()
            unauthorized = await service.check(
                CheckUpdateCommand(
                    authorization=f"Bearer {token_plain}",
                    instance_id=instance.id,
                    current_version="v8.1.0",
                    platform="windows",
                    license_status_digest="valid",
                )
            )
            license_row.expires_at = utc_now() - timedelta(seconds=1)
            license_row.features = ["advanced_model"]
            await session.flush()
            expired = await service.check(
                CheckUpdateCommand(
                    authorization=f"Bearer {token_plain}",
                    instance_id=instance.id,
                    current_version="v8.1.0",
                    platform="windows",
                    license_status_digest="valid",
                )
            )
            await session.rollback()

            assert update.update_available is True
            assert update.latest_version == "v8.2.0"
            assert update.release_sequence == base_sequence + 2
            assert update.package is not None
            assert update.package.checksum_sha256 == "b" * 64
            assert up_to_date.update_available is False
            assert up_to_date.reason == "up_to_date"
            assert unauthorized.update_available is False
            assert unauthorized.reason == "UPG-2003"
            assert expired.update_available is False
            assert expired.reason == "expired"
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_download_service_grant_one_time_cross_instance_and_expiry() -> None:
    """验证下载授权令牌签发、只存哈希、一次性消费、跨实例和过期拒绝。"""

    suffix = unique_suffix()
    key_path = write_private_key_file(suffix)
    package_path = make_package_zip(suffix, with_migrations=False)
    settings_obj = build_settings(suffix, token_ttl=1)
    token_plain = f"instance-token-{suffix}"
    try:
        signing_service, _ = build_signing_service(key_path)
        async with AsyncSessionLocal() as session:
            try:
                _, instance, _ = await seed_instance_license_token(
                    session,
                    suffix=suffix,
                    token_plain=token_plain,
                    features=["download_feature"],
                )
                version_service = VersionService(session, signing_service=signing_service, settings_obj=settings_obj)
                version_row = await version_service.create_version(
                    CreateVersionCommand(
                        version="v8.4.0",
                        platform="windows",
                        min_upgradable_version="v8.3.0",
                        max_upgradable_version="v8.3.9",
                        requires_feature="download_feature",
                    ),
                    context=request_context("download_version_create"),
                )
                ready = await version_service.attach_package(
                    AttachPackageCommand(version_id=version_row.id, source=package_path, file_name=package_path.name),
                    context=request_context("download_version_attach"),
                )
                published = await version_service.publish(ready.id, context=request_context("download_version_publish"))
                download_service = DownloadService(session, settings_obj=settings_obj)

                grant = await download_service.grant(
                    DownloadGrantCommand(
                        authorization=f"Bearer {token_plain}",
                        instance_id=instance.id,
                        version=published.version,
                        platform=published.platform,
                        license_status_digest="valid",
                        nonce=f"nonce_grant_{suffix}",
                        request_time=utc_now(),
                    ),
                    context=request_context("download_grant"),
                )
                stored_token = await session.get(InstanceToken, credential_hash(token_plain))
                stored_download_token = await session.scalar(
                    select(DownloadToken).where(DownloadToken.token_hash == credential_hash(grant.download_token))
                )
                package = await download_service.consume_download_token(
                    grant.download_token,
                    expected_instance_id=instance.id,
                    context=request_context("download_consume"),
                )
                with pytest.raises(UpgradeUnauthorizedError) as reused_error:
                    await download_service.consume_download_token(grant.download_token, expected_instance_id=instance.id)

                second_grant = await download_service.grant(
                    DownloadGrantCommand(
                        authorization=f"Bearer {token_plain}",
                        instance_id=instance.id,
                        version=published.version,
                        platform=published.platform,
                        license_status_digest="valid",
                        nonce=f"nonce_grant_cross_{suffix}",
                        request_time=utc_now(),
                    ),
                    context=request_context("download_grant_cross"),
                )
                with pytest.raises(UpgradeUnauthorizedError) as cross_error:
                    await download_service.consume_download_token(second_grant.download_token, expected_instance_id=f"other_{suffix}")
                second_record = await session.scalar(
                    select(DownloadToken).where(DownloadToken.token_hash == credential_hash(second_grant.download_token))
                )
                second_record.expires_at = utc_now() - timedelta(seconds=1)
                await session.flush()
                with pytest.raises(UpgradeUnauthorizedError) as expired_error:
                    await download_service.consume_download_token(second_grant.download_token, expected_instance_id=instance.id)

                grant_token_length = len(grant.download_token)
                stored_download_hash = stored_download_token.token_hash if stored_download_token else None
                stored_plaintext_missing = await session.get(DownloadToken, grant.download_token) is None
                package_path_exists = package.file_path.exists()
                used_after_consume = stored_download_token.used if stored_download_token else None
                instance_token_hash_still_only = stored_token.token_hash if stored_token else None
                await session.rollback()

                assert grant_token_length >= 43
                assert stored_download_hash == credential_hash(grant.download_token)
                assert stored_plaintext_missing is True
                assert used_after_consume is True
                assert package.version.id == published.id
                assert package_path_exists is True
                assert instance_token_hash_still_only == credential_hash(token_plain)
                assert reused_error.value.error_code == "UPG-2003"
                assert cross_error.value.error_code == "UPG-2003"
                assert expired_error.value.error_code == "UPG-2003"
            finally:
                await session.rollback()
    finally:
        key_path.unlink(missing_ok=True)
        package_path.unlink(missing_ok=True)
        cleanup_runtime(suffix)


def main() -> None:
    """演示 P8 测试文件路径。"""

    print(__file__)


if __name__ == "__main__":
    main()
