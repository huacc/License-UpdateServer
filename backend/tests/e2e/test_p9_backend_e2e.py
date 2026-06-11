"""P9 后端 API 全链路验收测试。"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, or_, select

from app.infrastructure.database.models import (
    ActivationCode,
    Admin,
    AdminSession,
    Customer,
    DownloadToken,
    Instance,
    InstanceToken,
    Lease,
    License,
    RequestNonce,
    Version,
)
from app.infrastructure.database.session import AsyncSessionLocal
from app.main import app
from app.modules.security.admin_auth import hash_admin_password
from app.modules.security.api_auth import credential_hash
from app.settings import settings


TEST_ROOT = Path(__file__).resolve().parent.parent
BACKEND_ROOT = TEST_ROOT.parent
FINGERPRINT = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
FACTOR_HASHES = {"cpu": "9f86d081884c7d65", "mac": "3b8c4f6e1b0a3978"}


def unique_suffix() -> str:
    """生成测试唯一后缀。"""

    return uuid4().hex[:12]


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    return datetime.now(UTC)


def write_ops_private_key() -> tuple[Path, bytes | None]:
    """写入测试用 OPS 私钥到配置指向路径。"""

    key_path = settings.ops_private_key_file
    key_path.parent.mkdir(parents=True, exist_ok=True)
    original_bytes = key_path.read_bytes() if key_path.exists() else None
    key_bytes = Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path.write_bytes(key_bytes)
    return key_path, original_bytes


def restore_ops_private_key(key_path: Path, original_bytes: bytes | None) -> None:
    """恢复测试前的 OPS 私钥文件状态。"""

    if original_bytes is None:
        key_path.unlink(missing_ok=True)
        return
    key_path.write_bytes(original_bytes)


def resolve_test_storage_file(file_path: str | None) -> Path | None:
    """把版本表中的相对包路径解析到测试允许清理的存储目录内。"""

    if not file_path:
        return None
    storage_root = (BACKEND_ROOT / "storage").resolve()
    package_file = (BACKEND_ROOT / file_path).resolve()
    if not package_file.is_relative_to(storage_root):
        return None
    return package_file


def make_zip_bytes(suffix: str) -> bytes:
    """生成真实 zip 升级包字节。"""

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("app/bin/merqfin.txt", f"p9-package-{suffix}")
    return buffer.getvalue()


def machine_code(instance_id: str) -> dict[str, object]:
    """生成契约机器码对象。"""

    return {
        "contract_version": "v1",
        "fingerprint_schema_version": "1",
        "instance_id": instance_id,
        "machine_fingerprint_hash": FINGERPRINT,
        "fingerprint_factors": ["cpu", "mac"],
        "factor_hashes": dict(FACTOR_HASHES),
        "platform": "windows",
        "generated_at": utc_now().isoformat().replace("+00:00", "Z"),
        "app_version": "v8.0.0",
    }


async def seed_admin(username: str, password: str) -> None:
    """创建测试管理员。"""

    async with AsyncSessionLocal() as session:
        async with session.begin():
            session.add(Admin(username=username, password_hash=hash_admin_password(password)))


async def seed_activation_code(*, suffix: str, customer_id: str, instance_id: str, activation_plain: str) -> None:
    """创建在线激活授权码。"""

    async with AsyncSessionLocal() as session:
        async with session.begin():
            session.add(
                ActivationCode(
                    id=f"act_p9_{suffix}",
                    code_hash=credential_hash(activation_plain),
                    customer_id=customer_id,
                    instance_id=instance_id,
                    edition="enterprise",
                    max_users=30,
                    features=["advanced_model", "download_feature"],
                    validity_days=30,
                    status="unused",
                )
            )


async def cleanup_suffix(suffix: str, admin_username: str) -> None:
    """清理 P9 E2E 持久化数据。"""

    package_files: list[Path] = []
    package_dirs: list[Path] = []
    async with AsyncSessionLocal() as session:
        async with session.begin():
            customer_ids = [row.id for row in (await session.scalars(select(Customer).where(Customer.name.contains(suffix)))).all()]
            instance_ids = [row.id for row in (await session.scalars(select(Instance).where(Instance.name.contains(suffix)))).all()]
            license_ids = [row.id for row in (await session.scalars(select(License).where(License.instance_id.in_(instance_ids)))).all()] if instance_ids else []
            version_rows = (
                await session.scalars(
                    select(Version).where(
                        or_(
                            Version.version.like(f"%{suffix}%"),
                            Version.release_notes.contains(suffix),
                            Version.uploaded_by == admin_username,
                        )
                    )
                )
            ).all()
            version_ids = [row.id for row in version_rows]
            for version_row in version_rows:
                package_file = resolve_test_storage_file(version_row.file_path)
                if package_file is not None:
                    package_files.append(package_file)
                    package_dirs.append(package_file.parent)
            if license_ids:
                await session.execute(delete(Lease).where(Lease.license_id.in_(license_ids)))
                await session.execute(delete(InstanceToken).where(InstanceToken.license_id.in_(license_ids)))
                await session.execute(delete(License).where(License.id.in_(license_ids)))
            if version_ids:
                await session.execute(delete(DownloadToken).where(DownloadToken.version_id.in_(version_ids)))
                await session.execute(delete(Version).where(Version.id.in_(version_ids)))
            if instance_ids:
                await session.execute(delete(RequestNonce).where(RequestNonce.instance_id.in_(instance_ids)))
                await session.execute(delete(ActivationCode).where(ActivationCode.instance_id.in_(instance_ids)))
                await session.execute(delete(Instance).where(Instance.id.in_(instance_ids)))
            if customer_ids:
                await session.execute(delete(Customer).where(Customer.id.in_(customer_ids)))
            await session.execute(delete(AdminSession).where(AdminSession.username == admin_username))
            await session.execute(delete(Admin).where(Admin.username == admin_username))
    for package_file in package_files:
        package_file.unlink(missing_ok=True)
    for package_dir in sorted(set(package_dirs), key=lambda path: len(path.parts), reverse=True):
        try:
            package_dir.rmdir()
        except OSError:
            pass


@pytest.mark.asyncio
async def test_p9_backend_api_e2e_flows() -> None:
    """验证 P9 三大业务流和关键安全点。"""

    suffix = unique_suffix()
    admin_username = f"admin_p9_{suffix}"
    admin_password = f"AdminPass-{suffix}"
    activation_plain = f"activation-p9-{suffix}"
    key_path, original_key = write_ops_private_key()
    try:
        await seed_admin(admin_username, admin_password)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            login_response = await client.post(
                "/admin/api/v1/auth/login",
                json={"username": admin_username, "password": admin_password},
                headers={"X-Request-ID": f"req_p9_login_{suffix}"},
            )
            assert login_response.status_code == 200
            session_token = login_response.json()["data"]["sessionToken"]
            admin_headers = {"Authorization": f"Bearer {session_token}", "X-Request-ID": f"req_p9_admin_{suffix}"}

            health_response = await client.get("/admin/api/v1/health", headers=admin_headers)
            assert health_response.status_code == 200
            health_checks = {item["name"]: item["status"] for item in health_response.json()["data"]["checks"]}
            assert health_checks["database"] == "ok"
            assert health_checks["storage"] == "ok"
            assert health_checks["keystore"] == "ok"

            customer_response = await client.post(
                "/admin/api/v1/customers",
                json={"name": f"P9客户{suffix}", "contact": "ops@example.com"},
                headers=admin_headers,
            )
            assert customer_response.status_code == 200
            customer_id = customer_response.json()["data"]["id"]
            extra_customer_response = await client.post(
                "/admin/api/v1/customers",
                json={"name": f"P9分页客户{suffix}", "contact": "ops-page@example.com"},
                headers=admin_headers,
            )
            assert extra_customer_response.status_code == 200
            paged_customers_response = await client.get(
                "/admin/api/v1/customers",
                params={"keyword": suffix, "limit": 1, "offset": 0},
                headers=admin_headers,
            )
            assert paged_customers_response.status_code == 200
            paged_customers = paged_customers_response.json()["data"]
            assert len(paged_customers["items"]) == 1
            assert paged_customers["total"] == 2
            instance_response = await client.post(
                "/admin/api/v1/instances",
                json={"customerId": customer_id, "name": f"P9在线实例{suffix}", "environment": "prod"},
                headers=admin_headers,
            )
            assert instance_response.status_code == 200
            instance_id = instance_response.json()["data"]["id"]
            await seed_activation_code(suffix=suffix, customer_id=customer_id, instance_id=instance_id, activation_plain=activation_plain)

            activation_response = await client.post(
                "/api/contract/v1/licenses/activations",
                json={
                    "contract_version": "v1",
                    "activation_code": activation_plain,
                    "instance_id": instance_id,
                    "machine_fingerprint_hash": FINGERPRINT,
                    "fingerprint_schema_version": "1",
                    "factor_hashes": FACTOR_HASHES,
                    "platform": "windows",
                    "app_version": "v8.0.0",
                    "nonce": f"nonce_activation_{suffix}",
                    "request_time": utc_now().isoformat().replace("+00:00", "Z"),
                },
            )
            assert activation_response.status_code == 200
            activation_body = activation_response.json()
            assert set(activation_body) == {"contract_version", "status", "license", "instance_token", "lease"}
            instance_token = activation_body["instance_token"]
            license_id = activation_body["license"]["license_id"]
            lease_id = activation_body["lease"]["lease_id"]

            renew_response = await client.post(
                "/api/contract/v1/licenses/leases",
                json={
                    "contract_version": "v1",
                    "instance_id": instance_id,
                    "license_id": license_id,
                    "machine_fingerprint_hash": FINGERPRINT,
                    "current_lease_id": lease_id,
                    "nonce": f"nonce_renew_{suffix}",
                    "request_time": utc_now().isoformat().replace("+00:00", "Z"),
                },
                headers={"Authorization": f"Bearer {instance_token}"},
            )
            assert renew_response.status_code == 200
            assert renew_response.json()["status"] == "active"

            version_response = await client.post(
                "/admin/api/v1/versions",
                json={
                    "version": f"v9.0.{int(suffix[:8], 16)}",
                    "platform": "windows",
                    "minUpgradableVersion": "v8.0.0",
                    "maxUpgradableVersion": "v8.9.9",
                    "releaseNotes": f"P9 E2E 发布 {suffix}",
                    "requiresFeature": "download_feature",
                },
                headers=admin_headers,
            )
            assert version_response.status_code == 200
            version_id = version_response.json()["data"]["id"]
            package_bytes = make_zip_bytes(suffix)
            package_response = await client.post(
                f"/admin/api/v1/versions/{version_id}/package",
                files={"file": (f"p9_{suffix}.zip", package_bytes, "application/zip")},
                headers=admin_headers,
            )
            assert package_response.status_code == 200
            assert package_response.json()["data"]["state"] == "ready"
            publish_response = await client.post(f"/admin/api/v1/versions/{version_id}/publish", headers=admin_headers)
            assert publish_response.status_code == 200
            assert publish_response.json()["data"]["state"] == "published"

            check_response = await client.post(
                "/api/contract/v1/updates/check",
                json={
                    "contract_version": "v1",
                    "instance_id": instance_id,
                    "current_version": "v8.0.0",
                    "platform": "windows",
                    "license_status_digest": "valid",
                    "channel": "stable",
                },
                headers={"Authorization": f"Bearer {instance_token}"},
            )
            assert check_response.status_code == 200
            check_body = check_response.json()
            assert check_body["update_available"] is True
            assert "release_sequence" in check_body
            manifest_response = await client.get(
                check_body["package"]["manifest_url"],
                headers={"Authorization": f"Bearer {instance_token}", "X-Request-ID": f"req_p9_manifest_{suffix}"},
            )
            assert manifest_response.status_code == 200
            manifest_body = manifest_response.json()
            assert manifest_body["contract_version"] == "v1"
            assert manifest_body["release_sequence"] == check_body["release_sequence"]
            assert manifest_body["signature_algorithm"] == "Ed25519"
            assert "signature" in manifest_body

            grant_response = await client.post(
                "/api/contract/v1/updates/download-grant",
                json={
                    "contract_version": "v1",
                    "instance_id": instance_id,
                    "version": publish_response.json()["data"]["version"],
                    "platform": "windows",
                    "license_status_digest": "valid",
                    "nonce": f"nonce_grant_{suffix}",
                    "request_time": utc_now().isoformat().replace("+00:00", "Z"),
                },
                headers={"Authorization": f"Bearer {instance_token}"},
            )
            assert grant_response.status_code == 200
            download_token = grant_response.json()["download_token"]
            replay_response = await client.post(
                "/api/contract/v1/updates/download-grant",
                json={
                    "contract_version": "v1",
                    "instance_id": instance_id,
                    "version": publish_response.json()["data"]["version"],
                    "platform": "windows",
                    "license_status_digest": "valid",
                    "nonce": f"nonce_grant_{suffix}",
                    "request_time": utc_now().isoformat().replace("+00:00", "Z"),
                },
                headers={"Authorization": f"Bearer {instance_token}", "X-Request-ID": f"req_p9_replay_{suffix}"},
            )
            assert replay_response.status_code == 409
            assert replay_response.json()["error_code"] == "SVC-3004"
            replay_audit_response = await client.get(
                "/admin/api/v1/audits",
                params={"action": "api.auth_failed", "request_id": f"req_p9_replay_{suffix}"},
                headers=admin_headers,
            )
            assert replay_audit_response.status_code == 200
            replay_audit_body = replay_audit_response.json()["data"]
            assert replay_audit_body["total"] == 1
            assert replay_audit_body["items"][0]["failureReason"] == "SVC-3004"

            download_response = await client.get(f"/api/contract/v1/updates/download?token={download_token}")
            assert download_response.status_code == 200
            assert download_response.content == package_bytes
            reused_download = await client.get(
                f"/api/contract/v1/updates/download?token={download_token}",
                headers={"X-Request-ID": f"req_p9_download_reuse_{suffix}"},
            )
            assert reused_download.status_code == 403
            assert reused_download.json()["error_code"] == "UPG-2003"
            download_audit_response = await client.get(
                "/admin/api/v1/audits",
                params={"action": "api.auth_failed", "request_id": f"req_p9_download_reuse_{suffix}"},
                headers=admin_headers,
            )
            assert download_audit_response.status_code == 200
            download_audit_body = download_audit_response.json()["data"]
            assert download_audit_body["total"] == 1
            assert download_audit_body["items"][0]["failureReason"] == "UPG-2003"

            offline_instance_response = await client.post(
                "/admin/api/v1/instances",
                json={"customerId": customer_id, "name": f"P9离线实例{suffix}", "environment": "dr"},
                headers=admin_headers,
            )
            offline_instance_id = offline_instance_response.json()["data"]["id"]
            parse_response = await client.post(
                "/admin/api/v1/licenses/machine-code/parse",
                json={"machineCode": machine_code(offline_instance_id)},
                headers=admin_headers,
            )
            assert parse_response.status_code == 200
            offline_issue_response = await client.post(
                "/admin/api/v1/licenses/offline-issue",
                json={
                    "machineCode": machine_code(offline_instance_id),
                    "edition": "enterprise",
                    "expiresAt": (utc_now() + timedelta(days=90)).isoformat().replace("+00:00", "Z"),
                    "maxUsers": 10,
                    "features": ["offline"],
                },
                headers=admin_headers,
            )
            assert offline_issue_response.status_code == 200
            assert offline_issue_response.json()["data"]["signedPayload"]["lease_required"] is False

            revoke_response = await client.post(
                f"/admin/api/v1/licenses/{license_id}/revoke",
                json={"reason": "P9 E2E 吊销感知"},
                headers=admin_headers,
            )
            assert revoke_response.status_code == 200
            revoked_renew = await client.post(
                "/api/contract/v1/licenses/leases",
                json={
                    "contract_version": "v1",
                    "instance_id": instance_id,
                    "license_id": license_id,
                    "machine_fingerprint_hash": FINGERPRINT,
                    "current_lease_id": renew_response.json()["lease"]["lease_id"],
                    "nonce": f"nonce_revoked_{suffix}",
                    "request_time": utc_now().isoformat().replace("+00:00", "Z"),
                },
                headers={"Authorization": f"Bearer {instance_token}"},
            )
            assert revoked_renew.status_code == 200
            assert revoked_renew.json()["status"] == "revoked"
    finally:
        await cleanup_suffix(suffix, admin_username)
        restore_ops_private_key(key_path, original_key)


def main() -> None:
    """演示 P9 E2E 测试文件路径。"""

    print(TEST_ROOT)


if __name__ == "__main__":
    main()
