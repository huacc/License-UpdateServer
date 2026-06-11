"""管理面版本发布接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_v1.schemas import VersionCreateRequest
from app.api.middleware.request_context import get_request_id_from_request
from app.core.exceptions import ResourceNotFoundError
from app.dependencies import current_admin
from app.infrastructure.database.models import Product, Version
from app.infrastructure.database.session import get_db
from app.services.admin_auth_service import AdminPrincipal
from app.services.audit_service import AuditContext
from app.services.version_service import AttachPackageCommand, CreateVersionCommand, VersionService


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/versions", tags=["admin_v1"])


def isoformat_utc(value: datetime | None) -> str | None:
    """格式化 UTC 时间文本。"""

    if value is None:
        return None
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def context_from_request(request: Request, principal: AdminPrincipal) -> AuditContext:
    """从请求生成审计上下文。"""

    logger.info("生成版本 API 审计上下文，意图=关联 request_id 与管理员")
    return AuditContext(request_id=get_request_id_from_request(request), operator=principal.username, ip=request.client.host if request.client else None)


def admin_response(request: Request, data: Any = None, message: str = "") -> dict[str, Any]:
    """生成管理面统一响应。"""

    return {"success": True, "data": data, "message": message, "requestId": get_request_id_from_request(request)}


async def version_body(version_row: Version, db: AsyncSession) -> dict[str, Any]:
    """转换版本 ORM 为管理面 camelCase 响应。"""

    logger.info("转换版本响应体，意图=输出 UI 约定字段")
    product = await db.get(Product, version_row.product_id)
    return {
        "id": version_row.id,
        "productId": version_row.product_id,
        "productCode": product.code if product is not None else version_row.product_id,
        "productName": product.name if product is not None else version_row.product_id,
        "version": version_row.version,
        "channel": version_row.channel,
        "platform": version_row.platform,
        "releaseNotes": version_row.release_notes,
        "minUpgradableVersion": version_row.min_upgradable_version,
        "maxUpgradableVersion": version_row.max_upgradable_version,
        "requiresFeature": version_row.requires_feature,
        "releaseSequence": version_row.release_sequence,
        "rollbackAllowed": version_row.rollback_allowed,
        "state": version_row.state,
        "fileName": version_row.file_name,
        "filePath": version_row.file_path,
        "size": version_row.size,
        "checksumSha256": version_row.checksum_sha256,
        "dbMigration": version_row.db_migration,
        "signedManifest": version_row.signed_manifest,
        "keyId": version_row.key_id,
        "uploadedBy": version_row.uploaded_by,
        "uploadedAt": isoformat_utc(version_row.uploaded_at),
        "createdAt": isoformat_utc(version_row.created_at),
    }


@router.get("")
async def list_versions(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
    channel: str | None = None,
    product_id: str | None = None,
    state: str | None = None,
    platform: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """版本列表。"""

    logger.info("调用版本列表 API，意图=分页筛选版本发布记录", extra={"username": principal.username})
    statement = select(Version)
    if product_id is not None:
        statement = statement.where(Version.product_id == product_id)
    if channel is not None:
        statement = statement.where(Version.channel == channel)
    if state is not None:
        statement = statement.where(Version.state == state)
    if platform is not None:
        statement = statement.where(Version.platform == platform)
    count_statement = select(func.count()).select_from(statement.order_by(None).subquery())
    rows = (await db.scalars(statement.order_by(Version.release_sequence.desc()).limit(limit).offset(offset))).all()
    total = int(await db.scalar(count_statement) or 0)
    return admin_response(request, {"items": [await version_body(row, db) for row in rows], "total": total, "page": offset // limit + 1, "pageSize": limit})


@router.post("")
async def create_version(
    payload: VersionCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """创建版本 draft。"""

    service = VersionService(db)
    version_row = await service.create_version(
        CreateVersionCommand(
            product_id=payload.product_id,
            version=payload.version,
            platform=payload.platform,
            min_upgradable_version=payload.min_upgradable_version,
            max_upgradable_version=payload.max_upgradable_version,
            channel=payload.channel,
            release_notes=payload.release_notes,
            requires_feature=payload.requires_feature,
            rollback_allowed=payload.rollback_allowed,
            db_migration=payload.db_migration,
        ),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, await version_body(version_row, db), "版本已创建")


@router.get("/{version_id}")
async def get_version(
    version_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """版本详情。"""

    logger.info("调用版本详情 API，意图=读取版本与签名 manifest", extra={"username": principal.username})
    version_row = await db.get(Version, version_id)
    if version_row is None:
        raise ResourceNotFoundError(message="版本不存在")
    return admin_response(request, await version_body(version_row, db))


@router.post("/{version_id}/package")
async def upload_package(
    version_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
    file: UploadFile = File(...),
) -> dict[str, Any]:
    """上传升级包并执行 checksum+manifest 签名。"""

    logger.info("调用版本包上传 API，意图=落盘升级包并签名 manifest", extra={"username": principal.username})
    version_row = await VersionService(db).attach_package(
        AttachPackageCommand(version_id=version_id, source=file.file, file_name=file.filename or f"{version_id}.pkg"),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, await version_body(version_row, db), "升级包已签名")


@router.post("/{version_id}/publish")
async def publish_version(
    version_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """发布版本。"""

    version_row = await VersionService(db).publish(version_id, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, await version_body(version_row, db), "版本已发布")


@router.post("/{version_id}/unpublish")
async def unpublish_version(
    version_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """下架版本。"""

    version_row = await VersionService(db).unpublish(version_id, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, await version_body(version_row, db), "版本已下架")


@router.get("/{version_id}/manifest")
async def get_manifest(
    version_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """查看签名 manifest。"""

    logger.info("调用 manifest 查看 API，意图=回显签名与 checksum 状态", extra={"username": principal.username})
    version_row = await db.get(Version, version_id)
    if version_row is None:
        raise ResourceNotFoundError(message="版本不存在")
    return admin_response(request, {"versionId": version_row.id, "signedManifest": version_row.signed_manifest, "checksumSha256": version_row.checksum_sha256})


def main() -> None:
    """演示版本路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
