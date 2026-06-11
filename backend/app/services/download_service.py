"""下载授权与升级包流式下载服务。

本模块落实 P8.4：
- `download-grant` 通过 Bearer `instance_token` 和 nonce/request_time 防重放后签发一次性令牌。
- 明文 `download_token` 只在响应中出现一次，数据库仅保存 SHA-256 哈希。
- 下载端点通过 CAS 将令牌置为 used，重复、过期、跨实例均拒绝为 `UPG-2003`。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UpgradeUnauthorizedError
from app.domain.rules.compatibility_rules import feature_authorized
from app.domain.rules.license_state_rules import LicenseStateInput, compute_license_state
from app.domain.value_objects.degradation_policy import DegradationPolicy
from app.domain.value_objects.license_state import LicenseState
from app.infrastructure.database.models import DownloadToken, License, Version
from app.infrastructure.repositories.download_token_repository import DownloadTokenRepository
from app.infrastructure.repositories.license_repository import LicenseRepository
from app.infrastructure.repositories.version_repository import VersionRepository
from app.modules.package.storage import PackageStorage
from app.modules.security.api_auth import credential_hash, generate_opaque_token
from app.services.api_auth_service import ApiAuthService
from app.services.audit_service import AuditAction, AuditContext, AuditService
from app.settings import Settings, settings


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DownloadGrantCommand:
    """下载授权命令。"""

    authorization: str | None
    instance_id: str
    version: str
    license_status_digest: str
    nonce: str
    request_time: datetime | str
    platform: str | None = None
    download_endpoint: str = "/api/contract/v1/updates/download"


@dataclass(frozen=True)
class DownloadGrant:
    """下载授权结果。"""

    download_url: str
    download_token: str
    token_expires_at: datetime
    one_time: bool = True

    def to_contract_body(self) -> dict[str, Any]:
        """转换为契约 §5.6 响应体。"""

        logger.info("转换下载授权响应体，意图=输出 contract_v1 字段")
        return {
            "contract_version": "v1",
            "download_url": self.download_url,
            "download_token": self.download_token,
            "token_expires_at": isoformat_utc(self.token_expires_at),
            "one_time": self.one_time,
        }


@dataclass(frozen=True)
class DownloadPackage:
    """已授权可下载的包元数据。"""

    token: DownloadToken
    version: Version
    file_path: Path


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一下载令牌签发和过期判断")
    return datetime.now(UTC)


def normalize_datetime(value: datetime) -> datetime:
    """规范化时间为 UTC aware datetime。"""

    logger.info("规范化下载令牌时间，意图=兼容 SQLite naive datetime")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def isoformat_utc(value: datetime) -> str:
    """格式化 UTC 时间为契约文本。"""

    logger.info("格式化下载令牌过期时间，意图=写入 contract_v1 响应")
    return normalize_datetime(value).isoformat().replace("+00:00", "Z")


def _license_state(license_row: License) -> LicenseState:
    """计算 License 当前状态。"""

    logger.info("计算下载授权 License 状态，意图=过期或吊销时拒绝下载授权")
    return compute_license_state(
        LicenseStateInput(
            issued_at=license_row.issued_at,
            expires_at=license_row.expires_at,
            state=license_row.state,
            revoked_at=license_row.revoked_at,
            degradation_policy=DegradationPolicy.from_dict(license_row.degradation_policy),
        ),
        utc_now(),
    )


class DownloadService:
    """下载授权应用服务。"""

    def __init__(self, session: AsyncSession, *, settings_obj: Settings = settings, storage: PackageStorage | None = None) -> None:
        """初始化下载授权服务。"""

        logger.info("初始化下载服务，意图=绑定下载令牌、版本、License 和认证服务")
        self.session = session
        self.settings = settings_obj
        self.storage = storage or PackageStorage(settings_obj)
        self.download_token_repository = DownloadTokenRepository(session)
        self.version_repository = VersionRepository(session)
        self.license_repository = LicenseRepository(session)
        self.api_auth_service = ApiAuthService(session)
        self.audit_service = AuditService(session)

    async def grant(self, command: DownloadGrantCommand, *, context: AuditContext | None = None) -> DownloadGrant:
        """签发一次性下载授权令牌。"""

        logger.info("签发下载授权，意图=校验授权后返回一次性 download_token", extra={"instance_id": command.instance_id})
        credential = await self.api_auth_service.verify_instance_token_from_authorization(
            command.authorization,
            expected_instance_id=command.instance_id,
            context=context,
        )
        await self.api_auth_service.assert_fresh(command.instance_id, command.nonce, command.request_time, context=context)
        license_row = await self.license_repository.get(credential.license_id)
        version_row = await self.version_repository.get_by_version(
            command.version,
            platform=command.platform,
            product_id=license_row.product_id if license_row is not None else None,
        )
        if not self._authorized(license_row, version_row, command.license_status_digest):
            await self.audit_service.record_security_failure(
                AuditAction.UPDATE_DOWNLOAD_GRANT,
                context=context,
                instance_id=command.instance_id,
                version_id=version_row.id if version_row is not None else None,
                failure_reason=UpgradeUnauthorizedError.default_definition.error_code,
            )
            raise UpgradeUnauthorizedError()

        assert version_row is not None
        expires_at = utc_now() + timedelta(seconds=self.settings.download_token_ttl_seconds)
        plaintext_token = generate_opaque_token(32)
        await self.download_token_repository.add_token(
            token_hash=credential_hash(plaintext_token),
            version_id=version_row.id,
            instance_id=command.instance_id,
            expires_at=expires_at,
        )
        await self.audit_service.record(
            AuditAction.UPDATE_DOWNLOAD_GRANT,
            context=context,
            instance_id=command.instance_id,
            version_id=version_row.id,
        )
        return DownloadGrant(
            download_url=f"{command.download_endpoint}?token={plaintext_token}",
            download_token=plaintext_token,
            token_expires_at=expires_at,
        )

    async def consume_download_token(
        self,
        download_token: str,
        *,
        expected_instance_id: str | None = None,
        context: AuditContext | None = None,
    ) -> DownloadPackage:
        """消费一次性下载令牌并返回包路径。"""

        logger.info("消费下载令牌，意图=CAS 置 used 并返回可流式下载的包")
        token_hash = credential_hash(download_token)
        record = await self.download_token_repository.get_by_token_hash(token_hash)
        try:
            if record is None or record.used:
                raise UpgradeUnauthorizedError()
            if normalize_datetime(record.expires_at) <= utc_now():
                raise UpgradeUnauthorizedError(message="下载授权已过期")
            if expected_instance_id is not None and record.instance_id != expected_instance_id:
                raise UpgradeUnauthorizedError(message="下载授权与实例不匹配")
            affected = await self.download_token_repository.consume_unused(token_hash)
            if affected != 1:
                raise UpgradeUnauthorizedError()
            version_row = await self.version_repository.get(record.version_id)
            if version_row is None or version_row.state != "published" or not version_row.file_path:
                raise UpgradeUnauthorizedError(message="下载版本不可用")
        except UpgradeUnauthorizedError as exc:
            await self.audit_service.record_security_failure(
                AuditAction.API_AUTH_FAILED,
                context=context,
                instance_id=record.instance_id if record is not None else expected_instance_id,
                version_id=record.version_id if record is not None else None,
                failure_reason=exc.error_code,
            )
            raise
        await self.audit_service.record(
            AuditAction.UPDATE_DOWNLOAD,
            context=context,
            instance_id=record.instance_id,
            version_id=version_row.id,
        )
        return DownloadPackage(
            token=record,
            version=version_row,
            file_path=self.storage.resolve_package_path(version_row.file_path),
        )

    async def stream_package(self, download_token: str, *, context: AuditContext | None = None) -> FileResponse:
        """消费令牌并返回本地开发可用的 FileResponse。"""

        logger.info("流式返回升级包，意图=本地开发环境由应用退化为 FileResponse")
        package = await self.consume_download_token(download_token, context=context)
        return FileResponse(path=package.file_path, filename=package.version.file_name)

    def _authorized(self, license_row: License | None, version_row: Version | None, license_status_digest: str) -> bool:
        """判断指定 License 是否有下载目标版本的资格。"""

        logger.info("判断下载授权资格，意图=统一处理过期、未授权、下架和 feature 不满足")
        if license_row is None or version_row is None:
            return False
        if version_row.state != "published" or not version_row.file_path:
            return False
        if version_row.product_id != license_row.product_id:
            return False
        if license_status_digest not in {"valid", "expiring_soon"}:
            return False
        if _license_state(license_row) not in {LicenseState.VALID, LicenseState.EXPIRING_SOON}:
            return False
        return feature_authorized(version_row.requires_feature, list(license_row.features))


def main() -> None:
    """演示下载服务类型。"""

    logging.basicConfig(level=logging.INFO)
    print(DownloadService.__name__)


if __name__ == "__main__":
    main()
