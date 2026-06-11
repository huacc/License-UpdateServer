"""检查更新服务。

本模块落实 P8.3：
- 检查更新必须通过 Bearer `instance_token` 识别实例与 License。
- 只读取已发布版本，并复用 P8.1 兼容规则做 min/max 与 requires_feature 判定。
- 本服务无副作用，不签发下载令牌；下载授权由 `DownloadService` 负责。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UpgradeUnauthorizedError
from app.domain.rules.compatibility_rules import feature_authorized, find_upgrade
from app.domain.rules.license_state_rules import LicenseStateInput, compute_license_state
from app.domain.value_objects.degradation_policy import DegradationPolicy
from app.domain.value_objects.license_state import LicenseState
from app.infrastructure.database.models import License, Version
from app.infrastructure.repositories.license_repository import LicenseRepository
from app.infrastructure.repositories.version_repository import VersionRepository
from app.services.api_auth_service import ApiAuthService
from app.services.audit_service import AuditAction, AuditContext, AuditService


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CheckUpdateCommand:
    """检查更新命令。"""

    authorization: str | None
    instance_id: str
    current_version: str
    platform: str
    license_status_digest: str
    channel: str = "stable"


@dataclass(frozen=True)
class PackageMeta:
    """对客升级包公开元数据。"""

    size: int
    checksum_sha256: str
    min_upgradable_version: str
    max_upgradable_version: str
    manifest_url: str
    requires_feature: str | None = None


@dataclass(frozen=True)
class UpdateCheckResult:
    """检查更新结果。"""

    update_available: bool
    reason: str | None = None
    latest_version: str | None = None
    release_sequence: int | None = None
    force: bool = False
    release_notes: str | None = None
    package: PackageMeta | None = None

    def to_contract_body(self) -> dict[str, Any]:
        """转换为契约 §5.5 响应体。"""

        logger.info("转换检查更新响应体，意图=输出 contract_v1 字段")
        body: dict[str, Any] = {
            "contract_version": "v1",
            "update_available": self.update_available,
        }
        if not self.update_available:
            body["reason"] = self.reason
            return body
        body.update(
            {
                "latest_version": self.latest_version,
                "release_sequence": self.release_sequence,
                "force": self.force,
                "release_notes": self.release_notes,
                "package": self.package.__dict__ if self.package is not None else None,
            }
        )
        return body


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=检查 License 状态是否过期")
    return datetime.now(UTC)


def _manifest_url(version_row: Version) -> str:
    """生成 manifest 访问 URL。"""

    logger.info("生成 manifest URL，意图=为检查更新响应提供后续下载元数据入口")
    return f"/api/contract/v1/updates/manifest/{version_row.id}"


def _package_meta(version_row: Version) -> PackageMeta:
    """从版本记录生成对客包元数据。"""

    logger.info("生成升级包公开元数据，意图=返回 size/checksum/manifest_url/min/max")
    return PackageMeta(
        size=int(version_row.size or 0),
        checksum_sha256=str(version_row.checksum_sha256 or ""),
        min_upgradable_version=version_row.min_upgradable_version,
        max_upgradable_version=version_row.max_upgradable_version,
        manifest_url=_manifest_url(version_row),
        requires_feature=version_row.requires_feature,
    )


def _license_state(license_row: License) -> LicenseState:
    """计算 License 当前状态。"""

    logger.info("计算检查更新 License 状态，意图=过期或吊销时不返回可升级版本")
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


class UpdateService:
    """检查更新应用服务。"""

    def __init__(self, session: AsyncSession) -> None:
        """初始化检查更新服务。"""

        logger.info("初始化检查更新服务，意图=绑定版本、License 和实例凭据仓储")
        self.session = session
        self.version_repository = VersionRepository(session)
        self.license_repository = LicenseRepository(session)
        self.api_auth_service = ApiAuthService(session)
        self.audit_service = AuditService(session)

    async def check(self, command: CheckUpdateCommand, *, context: AuditContext | None = None) -> UpdateCheckResult:
        """执行检查更新。"""

        logger.info("执行检查更新，意图=返回可升级版本或明确 reason", extra={"instance_id": command.instance_id})
        credential = await self.api_auth_service.verify_instance_token_from_authorization(
            command.authorization,
            expected_instance_id=command.instance_id,
            context=context,
        )
        license_row = await self.license_repository.get(credential.license_id)
        if license_row is None:
            return UpdateCheckResult(update_available=False, reason="UPG-2003")
        state = _license_state(license_row)
        if state not in {LicenseState.VALID, LicenseState.EXPIRING_SOON}:
            return UpdateCheckResult(update_available=False, reason=state.value)
        if command.license_status_digest not in {"valid", "expiring_soon"}:
            return UpdateCheckResult(update_available=False, reason=command.license_status_digest)

        candidates = list(await self.version_repository.list_published(platform=command.platform, channel=command.channel, product_id=license_row.product_id))
        decision = find_upgrade(
            current_version=command.current_version,
            candidates=candidates,
            license_features=list(license_row.features),
            channel=command.channel,
            platform=command.platform,
        )
        if not decision.update_available:
            return UpdateCheckResult(update_available=False, reason=decision.reason)

        version_row = decision.candidate
        return UpdateCheckResult(
            update_available=True,
            latest_version=version_row.version,
            release_sequence=version_row.release_sequence,
            force=False,
            release_notes=version_row.release_notes,
            package=_package_meta(version_row),
        )

    async def get_manifest(
        self,
        version_id: str,
        *,
        authorization: str | None,
        context: AuditContext | None = None,
    ) -> dict[str, Any]:
        """读取对客可访问的签名 manifest。

        核心逻辑：manifest 是升级验签链路的一部分，必须验证 Bearer instance_token、
        License 当前状态、版本发布状态和功能授权后才能返回。
        """

        logger.info("读取对客签名 manifest，意图=补齐 check 返回 manifest_url 后的验签链路", extra={"version_id": version_id})
        credential = await self.api_auth_service.verify_instance_token_from_authorization(
            authorization,
            context=context,
        )
        license_row = await self.license_repository.get(credential.license_id)
        version_row = await self.version_repository.get(version_id)
        if not self._manifest_authorized(license_row, version_row):
            await self.audit_service.record_security_failure(
                AuditAction.API_AUTH_FAILED,
                context=context,
                instance_id=credential.instance_id,
                license_id=credential.license_id,
                version_id=version_id,
                failure_reason=UpgradeUnauthorizedError.default_definition.error_code,
            )
            raise UpgradeUnauthorizedError()
        assert version_row is not None
        assert version_row.signed_manifest is not None
        return dict(version_row.signed_manifest)

    def _manifest_authorized(self, license_row: License | None, version_row: Version | None) -> bool:
        """判断实例凭据是否允许读取目标 manifest。"""

        logger.info("判断 manifest 读取权限，意图=防止未授权实例获取升级包元数据")
        if license_row is None or version_row is None:
            return False
        if version_row.state != "published" or not version_row.signed_manifest:
            return False
        if version_row.product_id != license_row.product_id:
            return False
        if _license_state(license_row) not in {LicenseState.VALID, LicenseState.EXPIRING_SOON}:
            return False
        return feature_authorized(version_row.requires_feature, list(license_row.features))


def main() -> None:
    """演示检查更新服务类型。"""

    logging.basicConfig(level=logging.INFO)
    print(UpdateService.__name__)


if __name__ == "__main__":
    main()
