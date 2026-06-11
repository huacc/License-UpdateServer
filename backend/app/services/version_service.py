"""版本发布服务。

本模块落实 P8.2：
- 管理版本 `draft → processing → ready → published → archived` 生命周期。
- 升级包通过配置的相对目录落盘，数据库只保存相对路径。
- 后台完成 checksum、manifest 组装与 Ed25519 签名，只有 ready 版本允许发布。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ContractPayloadInvalidError, ResourceNotFoundError, VersionArchivedConflictError, VersionIncompatibleError
from app.domain.value_objects.business_scope import DEFAULT_PRODUCT_ID
from app.domain.value_objects.version_no import VersionNo
from app.infrastructure.database.models import Version
from app.infrastructure.repositories.version_repository import VersionRepository
from app.modules.package.checksum import package_contains_migrations, sha256_path
from app.modules.package.storage import PackageStorage
from app.modules.security.signing import SigningService, create_signing_service
from app.services.audit_service import AuditAction, AuditContext, AuditService
from app.services.business_scope_service import BusinessScopeService
from app.settings import Settings, settings


logger = logging.getLogger(__name__)
RELEASE_SEQUENCE_RETRY_LIMIT = 3


@dataclass(frozen=True)
class CreateVersionCommand:
    """创建版本命令。"""

    version: str
    platform: str
    min_upgradable_version: str
    max_upgradable_version: str
    product_id: str | None = DEFAULT_PRODUCT_ID
    channel: str = "stable"
    release_notes: str | None = None
    requires_feature: str | None = None
    rollback_allowed: bool = False
    db_migration: dict[str, Any] = field(default_factory=lambda: {"migrates": False})


@dataclass(frozen=True)
class AttachPackageCommand:
    """绑定升级包命令。"""

    version_id: str
    source: Path | BinaryIO
    file_name: str | None = None
    finalize: bool = True


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一版本发布服务时间")
    return datetime.now(UTC)


def isoformat_utc(value: datetime) -> str:
    """格式化 UTC 时间为契约使用的 RFC3339 文本。"""

    logger.info("格式化版本时间，意图=写入升级包 manifest")
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _ensure_audit_context(context: AuditContext | None) -> AuditContext:
    """确保版本服务调用有审计上下文。"""

    logger.info("确保版本服务审计上下文，意图=保证发布与下架可追溯")
    return context or AuditContext(request_id=f"req_{uuid4().hex}", operator="admin")


def _package_size(path: Path) -> int:
    """计算文件或目录总大小。"""

    logger.info("计算升级包大小，意图=写入 versions.size 与对客 package 元数据")
    if path.is_file():
        return path.stat().st_size
    if path.is_dir():
        return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())
    raise FileNotFoundError(f"升级包路径不存在: {path}")


def _requires_migration_directory(db_migration: dict[str, Any] | None) -> bool:
    """判断迁移声明是否要求包内存在 migrations 目录。"""

    logger.info("判断迁移声明，意图=声明 migrates=true 时阻止缺少 migrations 的包发布")
    return bool((db_migration or {}).get("migrates", False))


class VersionService:
    """版本发布应用服务。"""

    def __init__(
        self,
        session: AsyncSession,
        *,
        signing_service: SigningService | None = None,
        settings_obj: Settings = settings,
        storage: PackageStorage | None = None,
    ) -> None:
        """初始化版本发布服务。"""

        logger.info("初始化版本服务，意图=绑定版本仓储、签名服务、包存储和审计服务")
        self.session = session
        self.repository = VersionRepository(session)
        self.audit_service = AuditService(session)
        self.scope_service = BusinessScopeService(session)
        self.signing_service = signing_service or create_signing_service(settings_obj)
        self.settings = settings_obj
        self.storage = storage or PackageStorage(settings_obj)

    async def create_version(self, command: CreateVersionCommand, *, context: AuditContext | None = None) -> Version:
        """创建 draft 版本记录并分配单调 release_sequence。"""

        logger.info("创建版本记录，意图=生成 draft 并预留全局单调 release_sequence", extra={"version": command.version})
        await self.scope_service.get_active_product(command.product_id)
        VersionNo.parse(command.version)
        if VersionNo.parse(command.min_upgradable_version) > VersionNo.parse(command.max_upgradable_version):
            raise ContractPayloadInvalidError(message="min_upgradable_version 不能大于 max_upgradable_version")
        for attempt in range(1, RELEASE_SEQUENCE_RETRY_LIMIT + 1):
            try:
                return await self._create_version_with_next_sequence(command)
            except IntegrityError:
                logger.warning(
                    "release_sequence 分配冲突，意图=重新读取最大序号后重试",
                    extra={"version": command.version, "attempt": attempt},
                )
                if attempt == RELEASE_SEQUENCE_RETRY_LIMIT:
                    raise
        raise ContractPayloadInvalidError(message="release_sequence 分配失败")

    async def _create_version_with_next_sequence(self, command: CreateVersionCommand) -> Version:
        """在保存点内创建版本，冲突时让调用方重试。

        核心逻辑：`release_sequence` 仍由数据库唯一约束兜底；在 PG 并发创建版本时，
        若两个事务读到同一个 max+1，失败方会在保存点回滚后重新分配。
        """

        logger.info("尝试分配 release_sequence，意图=在唯一约束保护下创建版本草稿", extra={"version": command.version})
        async with self.session.begin_nested():
            next_sequence = await self.repository.get_max_release_sequence() + 1
            now = utc_now()
            version_row = Version(
                id=f"ver_{uuid4().hex[:24]}",
                product_id=command.product_id or DEFAULT_PRODUCT_ID,
                version=command.version,
                channel=command.channel,
                platform=command.platform,
                release_notes=command.release_notes,
                min_upgradable_version=command.min_upgradable_version,
                max_upgradable_version=command.max_upgradable_version,
                requires_feature=command.requires_feature,
                release_sequence=next_sequence,
                rollback_allowed=command.rollback_allowed,
                state="draft",
                db_migration=dict(command.db_migration),
                created_at=now,
            )
            self.session.add(version_row)
            await self.session.flush()
        return version_row

    async def attach_package(self, command: AttachPackageCommand, *, context: AuditContext | None = None) -> Version:
        """绑定升级包并可立即执行后台 finalize。"""

        logger.info("绑定升级包，意图=流式落盘后进入 processing 并触发 checksum+签名", extra={"version_id": command.version_id})
        version_row = await self.repository.get(command.version_id)
        if version_row is None:
            raise ResourceNotFoundError(message="版本不存在")
        if version_row.state not in {"draft", "ready"}:
            raise VersionArchivedConflictError(message="当前状态不允许重新上传升级包")

        source_name = command.file_name or (command.source.name if isinstance(command.source, Path) else f"{version_row.version}.pkg")
        relative_path = self.storage.save_stream(package_id=version_row.id, file_name=Path(source_name).name, source=command.source)
        package_path = self.storage.resolve_package_path(relative_path)
        version_row.file_name = Path(source_name).name
        version_row.file_path = relative_path
        version_row.size = _package_size(package_path)
        version_row.uploaded_at = utc_now()
        version_row.uploaded_by = (_ensure_audit_context(context)).operator
        version_row.checksum_sha256 = None
        version_row.signed_manifest = None
        version_row.key_id = None
        await self.repository.mark_state(version_row, "processing")
        if command.finalize:
            return await self.finalize_package(version_row.id, context=context)
        return version_row

    async def finalize_package(self, version_id: str, *, context: AuditContext | None = None) -> Version:
        """后台任务：计算 checksum、组装 manifest、签名并回写 ready。"""

        logger.info("后台完成升级包签名，意图=checksum+manifest+签名后回写 ready", extra={"version_id": version_id})
        ctx = _ensure_audit_context(context)
        version_row = await self.repository.get(version_id)
        if version_row is None:
            raise ResourceNotFoundError(message="版本不存在")
        if not version_row.file_path:
            raise ContractPayloadInvalidError(message="版本未上传升级包")
        package_path = self.storage.resolve_package_path(version_row.file_path)
        try:
            if _requires_migration_directory(version_row.db_migration) and not package_contains_migrations(package_path):
                raise VersionIncompatibleError(message="声明 db_migration.migrates=true 但升级包内缺少 migrations/ 目录")
            version_row.checksum_sha256 = sha256_path(package_path)
            version_row.size = _package_size(package_path)
            unsigned_manifest = self.build_manifest(version_row)
            signed_manifest = self.signing_service.sign_manifest(unsigned_manifest)
            version_row.signed_manifest = signed_manifest
            version_row.key_id = str(signed_manifest["key_id"])
            await self.repository.mark_state(version_row, "ready")
            return version_row
        except Exception as exc:
            await self.repository.mark_state(version_row, "draft")
            await self.audit_service.record_failure(
                "version.package_failed",
                context=ctx,
                version_id=version_row.id,
                failure_reason=getattr(exc, "error_code", exc.__class__.__name__),
            )
            raise

    async def publish(self, version_id: str, *, context: AuditContext | None = None) -> Version:
        """发布 ready 版本。"""

        logger.info("发布版本，意图=让已签名版本进入对客检查更新结果", extra={"version_id": version_id})
        ctx = _ensure_audit_context(context)
        version_row = await self.repository.get(version_id)
        if version_row is None:
            raise ResourceNotFoundError(message="版本不存在")
        if version_row.state != "ready" or not version_row.signed_manifest:
            raise VersionArchivedConflictError(message="版本必须 ready 且已签名后才能发布")
        await self.repository.mark_state(version_row, "published")
        await self.audit_service.record(
            AuditAction.VERSION_PUBLISH,
            context=ctx,
            version_id=version_row.id,
        )
        return version_row

    async def unpublish(self, version_id: str, *, context: AuditContext | None = None) -> Version:
        """下架已发布版本，不回退 release_sequence。"""

        logger.info("下架版本，意图=让版本退出检查更新结果且不下调 release_sequence", extra={"version_id": version_id})
        ctx = _ensure_audit_context(context)
        version_row = await self.repository.get(version_id)
        if version_row is None:
            raise ResourceNotFoundError(message="版本不存在")
        if version_row.state != "published":
            raise VersionArchivedConflictError(message="只有 published 版本可以下架")
        await self.repository.mark_state(version_row, "archived")
        await self.audit_service.record(
            AuditAction.VERSION_UNPUBLISH,
            context=ctx,
            version_id=version_row.id,
        )
        return version_row

    def build_manifest(self, version_row: Version) -> dict[str, Any]:
        """组装契约 §7 的未签名 manifest。"""

        logger.info("组装未签名 manifest，意图=集中保证升级包 manifest 字段与契约一致", extra={"version_id": version_row.id})
        if version_row.checksum_sha256 is None or version_row.size is None or version_row.file_name is None:
            raise ContractPayloadInvalidError(message="版本缺少包元数据，不能生成 manifest")
        released_at = version_row.uploaded_at or utc_now()
        return {
            "contract_version": "v1",
            "product_id": version_row.product_id,
            "package_id": version_row.id,
            "version": version_row.version,
            "released_at": isoformat_utc(released_at),
            "channel": version_row.channel,
            "platform": version_row.platform,
            "file_name": version_row.file_name,
            "size": version_row.size,
            "checksum_sha256": version_row.checksum_sha256,
            "release_sequence": version_row.release_sequence,
            "min_upgradable_version": version_row.min_upgradable_version,
            "max_upgradable_version": version_row.max_upgradable_version,
            "requires_feature": version_row.requires_feature,
            "rollback_allowed": version_row.rollback_allowed,
            "db_migration": dict(version_row.db_migration or {"migrates": False}),
        }


def main() -> None:
    """演示版本服务类型。"""

    logging.basicConfig(level=logging.INFO)
    print(VersionService.__name__)


if __name__ == "__main__":
    main()
