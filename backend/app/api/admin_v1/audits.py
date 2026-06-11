"""管理面审计日志接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.middleware.request_context import get_request_id_from_request
from app.core.exceptions import ResourceNotFoundError
from app.dependencies import current_admin
from app.infrastructure.database.models import AuditLog
from app.infrastructure.database.session import get_db
from app.services.admin_auth_service import AdminPrincipal
from app.services.audit_service import AuditService


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/audits", tags=["admin_v1"])


def isoformat_utc(value: datetime) -> str:
    """格式化 UTC 时间文本。"""

    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def admin_response(request: Request, data: Any = None, message: str = "") -> dict[str, Any]:
    """生成管理面统一响应。"""

    return {"success": True, "data": data, "message": message, "requestId": get_request_id_from_request(request)}


def audit_body(row: AuditLog) -> dict[str, Any]:
    """转换审计 ORM 为管理面响应。"""

    logger.info("转换审计响应体，意图=输出 UI 约定字段")
    return {
        "id": row.id,
        "requestId": row.request_id,
        "occurredAt": isoformat_utc(row.occurred_at),
        "operator": row.operator,
        "action": row.action,
        "customerId": row.customer_id,
        "instanceId": row.instance_id,
        "licenseId": row.license_id,
        "versionId": row.version_id,
        "result": row.result,
        "ip": row.ip,
        "paramsDigest": row.params_digest,
        "failureReason": row.failure_reason,
        "durationMs": row.duration_ms,
    }


@router.get("")
async def list_audits(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
    customer_id: str | None = None,
    instance_id: str | None = None,
    license_id: str | None = None,
    version_id: str | None = None,
    action: str | None = None,
    result: str | None = None,
    request_id: str | None = None,
    audit_id: str | None = None,
    keyword: str | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """审计日志列表。"""

    logger.info("调用审计列表 API，意图=按对象和动作追溯敏感操作", extra={"username": principal.username})
    statement = select(AuditLog)
    conditions = []
    if customer_id is not None:
        conditions.append(AuditLog.customer_id == customer_id)
    if instance_id is not None:
        conditions.append(AuditLog.instance_id == instance_id)
    if license_id is not None:
        conditions.append(AuditLog.license_id == license_id)
    if version_id is not None:
        conditions.append(AuditLog.version_id == version_id)
    if action is not None:
        conditions.append(AuditLog.action == action)
    if result is not None:
        conditions.append(AuditLog.result == result)
    if occurred_from is not None:
        conditions.append(AuditLog.occurred_at >= occurred_from)
    if occurred_to is not None:
        conditions.append(AuditLog.occurred_at <= occurred_to)
    if request_id is not None:
        conditions.append(AuditLog.request_id == request_id)
    if audit_id is not None:
        conditions.append(AuditLog.id == audit_id)
    if keyword:
        conditions.append(
            or_(
                AuditLog.id.contains(keyword),
                AuditLog.request_id.contains(keyword),
                AuditLog.operator.contains(keyword),
                AuditLog.params_digest.contains(keyword),
            )
        )
    for condition in conditions:
        statement = statement.where(condition)
    count_statement = select(func.count()).select_from(statement.order_by(None).subquery())
    rows = (await db.scalars(statement.order_by(AuditLog.occurred_at.desc()).limit(limit).offset(offset))).all()
    total = int(await db.scalar(count_statement) or 0)
    return admin_response(request, {"items": [audit_body(row) for row in rows], "total": total, "page": offset // limit + 1, "pageSize": limit})


@router.get("/{audit_id}")
async def get_audit(
    audit_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """审计详情。"""

    logger.info("调用审计详情 API，意图=读取单条 append-only 审计记录", extra={"username": principal.username})
    row = await AuditService(db).repository.get(audit_id)
    if row is None:
        raise ResourceNotFoundError(message="审计记录不存在")
    return admin_response(request, audit_body(row))


def main() -> None:
    """演示审计路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
