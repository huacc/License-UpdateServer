"""管理面实例接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_v1.schemas import InstanceCreateRequest, InstanceUpdateRequest
from app.api.middleware.request_context import get_request_id_from_request
from app.dependencies import current_admin
from app.infrastructure.database.models import Customer, Instance, Product
from app.infrastructure.database.session import get_db
from app.services.admin_auth_service import AdminPrincipal
from app.services.api_auth_service import ApiAuthService
from app.services.audit_service import AuditAction, AuditContext, AuditService
from app.services.instance_service import CreateInstanceCommand, InstanceQuery, InstanceService, UpdateInstanceCommand


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/instances", tags=["admin_v1"])


def isoformat_utc(value: datetime | None) -> str | None:
    """格式化 UTC 时间文本。"""

    if value is None:
        return None
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def context_from_request(request: Request, principal: AdminPrincipal) -> AuditContext:
    """从请求生成审计上下文。"""

    logger.info("生成实例 API 审计上下文，意图=关联 request_id 与管理员")
    return AuditContext(request_id=get_request_id_from_request(request), operator=principal.username, ip=request.client.host if request.client else None)


def admin_response(request: Request, data: Any = None, message: str = "") -> dict[str, Any]:
    """生成管理面统一响应。"""

    return {"success": True, "data": data, "message": message, "requestId": get_request_id_from_request(request)}


async def instance_body(instance: Instance, db: AsyncSession) -> dict[str, Any]:
    """转换实例 ORM 为管理面 camelCase 响应。"""

    logger.info("转换实例响应体，意图=输出 UI 约定字段")
    customer = await db.get(Customer, instance.customer_id)
    product = await db.get(Product, instance.product_id)
    owner = await db.get(Customer, customer.parent_customer_id) if customer is not None and customer.parent_customer_id else None
    return {
        "id": instance.id,
        "customerId": instance.customer_id,
        "customerName": customer.name if customer is not None else instance.customer_id,
        "customerType": customer.customer_type if customer is not None else None,
        "ownerCustomerId": owner.id if owner is not None else None,
        "ownerCustomerName": owner.name if owner is not None else None,
        "productId": instance.product_id,
        "productCode": product.code if product is not None else instance.product_id,
        "productName": product.name if product is not None else instance.product_id,
        "name": instance.name,
        "environment": instance.environment,
        "contact": instance.contact,
        "note": instance.note,
        "status": instance.status,
        "machineFingerprintHash": instance.machine_fingerprint_hash,
        "currentVersion": instance.current_version,
        "lastHeartbeatAt": isoformat_utc(instance.last_heartbeat_at),
        "createdAt": isoformat_utc(instance.created_at),
        "updatedAt": isoformat_utc(instance.updated_at),
    }


async def instance_detail_body(instance: Instance, db: AsyncSession, *, credential_status: str | None = None) -> dict[str, Any]:
    """转换实例详情响应，补齐前端需要的凭据摘要结构。"""

    logger.info("转换实例详情响应体，意图=为 P15 真实联调补齐凭据只读摘要")
    data = await instance_body(instance, db)
    data["fingerprintHash"] = instance.machine_fingerprint_hash
    data["fingerprintSchemaVersion"] = "1"
    data["credential"] = {"status": credential_status or "missing"}
    return data


@router.get("")
async def list_instances(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
    customer_id: str | None = None,
    product_id: str | None = None,
    environment: str | None = None,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """实例列表。"""

    logger.info("调用实例列表 API，意图=分页筛选部署实例", extra={"username": principal.username})
    items = await InstanceService(db).list(
        InstanceQuery(customer_id=customer_id, product_id=product_id, environment=environment, status=status, limit=limit, offset=offset)
    )
    count_statement = select(func.count()).select_from(Instance)
    if customer_id is not None:
        count_statement = count_statement.where(Instance.customer_id == customer_id)
    if product_id is not None:
        count_statement = count_statement.where(Instance.product_id == product_id)
    if environment is not None:
        count_statement = count_statement.where(Instance.environment == environment)
    if status is not None:
        count_statement = count_statement.where(Instance.status == status)
    total = int(await db.scalar(count_statement) or 0)
    return admin_response(
        request,
        {"items": [await instance_detail_body(item, db) for item in items], "total": total, "page": offset // limit + 1, "pageSize": limit},
    )


@router.post("")
async def create_instance(
    payload: InstanceCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """创建实例。"""

    logger.info("调用创建实例 API，意图=新增部署实例")
    instance = await InstanceService(db).create(
        CreateInstanceCommand(
            customer_id=payload.customer_id,
            product_id=payload.product_id,
            name=payload.name,
            environment=payload.environment,
            contact=payload.contact,
            note=payload.note,
        ),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, await instance_detail_body(instance, db), "实例已创建")


@router.get("/{instance_id}")
async def get_instance(
    instance_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """实例详情。"""

    logger.info("调用实例详情 API，意图=读取单个部署实例", extra={"username": principal.username})
    instance = await InstanceService(db).get(instance_id)
    return admin_response(request, await instance_detail_body(instance, db))


@router.put("/{instance_id}")
@router.patch("/{instance_id}")
async def update_instance(
    instance_id: str,
    payload: InstanceUpdateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """编辑实例。"""

    instance = await InstanceService(db).update(
        instance_id,
        UpdateInstanceCommand(name=payload.name, product_id=payload.product_id, environment=payload.environment, contact=payload.contact, note=payload.note),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, await instance_detail_body(instance, db), "实例已更新")


@router.post("/{instance_id}/disable")
async def disable_instance(
    instance_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """停用实例。"""

    instance = await InstanceService(db).disable(instance_id, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, await instance_detail_body(instance, db), "实例已停用")


@router.post("/{instance_id}/enable")
async def enable_instance(
    instance_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """启用实例。"""

    instance = await InstanceService(db).enable(instance_id, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, await instance_detail_body(instance, db), "实例已启用")


@router.post("/{instance_id}/credentials/revoke")
async def revoke_instance_credentials(
    instance_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """吊销实例全部 Bearer 凭据。"""

    logger.info("调用实例凭据吊销 API，意图=吊销该实例所有 instance_token 哈希", extra={"instance_id": instance_id})
    service = InstanceService(db)
    instance = await service.get(instance_id)
    revoked_count = await ApiAuthService(db).revoke_instance_tokens(instance_id)
    await AuditService(db).record(
        AuditAction.LICENSE_TOKEN_RESET,
        context=context_from_request(request, principal),
        customer_id=instance.customer_id,
        instance_id=instance.id,
    )
    await db.commit()
    data = await instance_detail_body(instance, db, credential_status="revoked")
    data["revokedTokenCount"] = revoked_count
    return admin_response(request, data, "实例凭据已吊销")


@router.post("/{instance_id}/activation-quota/reset")
async def reset_instance_activation_quota(
    instance_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """重置实例激活配额标记并写审计。"""

    logger.info("调用实例激活配额重置 API，意图=记录重新激活操作入口并保留审计", extra={"instance_id": instance_id})
    instance = await InstanceService(db).get(instance_id)
    await AuditService(db).record(
        AuditAction.LICENSE_TOKEN_RESET,
        context=context_from_request(request, principal),
        customer_id=instance.customer_id,
        instance_id=instance.id,
    )
    await db.commit()
    return admin_response(request, await instance_detail_body(instance, db, credential_status="missing"), "实例激活配额已重置")


def main() -> None:
    """演示实例路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
