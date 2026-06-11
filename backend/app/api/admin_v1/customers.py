"""管理面客户接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_v1.schemas import CustomerCreateRequest, CustomerUpdateRequest
from app.api.middleware.request_context import get_request_id_from_request
from app.dependencies import current_admin
from app.infrastructure.database.models import Customer, CustomerProductBinding, Instance
from app.infrastructure.database.session import get_db
from app.services.admin_auth_service import AdminPrincipal
from app.services.audit_service import AuditContext
from app.services.customer_service import CreateCustomerCommand, CustomerQuery, CustomerService, UpdateCustomerCommand


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/customers", tags=["admin_v1"])


def isoformat_utc(value: datetime) -> str:
    """格式化 UTC 时间文本。"""

    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def context_from_request(request: Request, principal: AdminPrincipal) -> AuditContext:
    """从请求生成审计上下文。"""

    logger.info("生成客户 API 审计上下文，意图=关联 request_id 与管理员")
    return AuditContext(request_id=get_request_id_from_request(request), operator=principal.username, ip=request.client.host if request.client else None)


def admin_response(request: Request, data: Any = None, message: str = "") -> dict[str, Any]:
    """生成管理面统一响应。"""

    return {"success": True, "data": data, "message": message, "requestId": get_request_id_from_request(request)}


async def customer_body(customer: Customer, db: AsyncSession) -> dict[str, Any]:
    """转换客户 ORM 为管理面 camelCase 响应。"""

    logger.info("转换客户响应体，意图=输出 UI 约定字段")
    parent_name: str | None = None
    if customer.parent_customer_id:
        parent = await db.get(Customer, customer.parent_customer_id)
        parent_name = parent.name if parent is not None else None
    instance_count = int(await db.scalar(select(func.count()).select_from(Instance).where(Instance.customer_id == customer.id)) or 0)
    product_count = int(
        await db.scalar(
            select(func.count()).select_from(CustomerProductBinding).where(
                CustomerProductBinding.end_customer_id == customer.id,
                CustomerProductBinding.status == "active",
            )
        )
        or 0
    )
    return {
        "id": customer.id,
        "name": customer.name,
        "customerType": customer.customer_type,
        "parentCustomerId": customer.parent_customer_id,
        "parentCustomerName": parent_name,
        "contact": customer.contact,
        "note": customer.note,
        "status": customer.status,
        "instanceCount": instance_count,
        "productCount": product_count,
        "createdAt": isoformat_utc(customer.created_at),
        "updatedAt": isoformat_utc(customer.updated_at),
    }


@router.get("")
async def list_customers(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
    keyword: str | None = None,
    status: str | None = None,
    customer_type: str | None = None,
    parent_customer_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """客户列表。"""

    logger.info("调用客户列表 API，意图=分页筛选客户台账", extra={"username": principal.username})
    items = await CustomerService(db).list(
        CustomerQuery(keyword=keyword, status=status, customer_type=customer_type, parent_customer_id=parent_customer_id, limit=limit, offset=offset)
    )
    count_statement = select(func.count()).select_from(Customer)
    if keyword:
        count_statement = count_statement.where(Customer.name.contains(keyword) | Customer.contact.contains(keyword))
    if status:
        count_statement = count_statement.where(Customer.status == status)
    if customer_type:
        count_statement = count_statement.where(Customer.customer_type == customer_type)
    if parent_customer_id:
        count_statement = count_statement.where(Customer.parent_customer_id == parent_customer_id)
    total = int(await db.scalar(count_statement) or 0)
    return admin_response(request, {"items": [await customer_body(item, db) for item in items], "total": total, "page": offset // limit + 1, "pageSize": limit})


@router.post("")
async def create_customer(
    payload: CustomerCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """创建客户。"""

    logger.info("调用创建客户 API，意图=新增客户台账", extra={"username": principal.username})
    customer = await CustomerService(db).create(
        CreateCustomerCommand(
            name=payload.name,
            customer_type=payload.customer_type,
            parent_customer_id=payload.parent_customer_id,
            contact=payload.contact,
            note=payload.note,
        ),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, await customer_body(customer, db), "客户已创建")


@router.get("/{customer_id}")
async def get_customer(
    customer_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """客户详情。"""

    logger.info("调用客户详情 API，意图=读取单个客户", extra={"username": principal.username})
    customer = await CustomerService(db).get(customer_id)
    return admin_response(request, await customer_body(customer, db))


@router.put("/{customer_id}")
@router.patch("/{customer_id}")
async def update_customer(
    customer_id: str,
    payload: CustomerUpdateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """编辑客户。"""

    logger.info("调用编辑客户 API，意图=更新客户资料", extra={"username": principal.username})
    customer = await CustomerService(db).update(
        customer_id,
        UpdateCustomerCommand(
            name=payload.name,
            customer_type=payload.customer_type,
            parent_customer_id=payload.parent_customer_id,
            contact=payload.contact,
            note=payload.note,
        ),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, await customer_body(customer, db), "客户已更新")


@router.post("/{customer_id}/disable")
async def disable_customer(
    customer_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """停用客户。"""

    customer = await CustomerService(db).disable(customer_id, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, await customer_body(customer, db), "客户已停用")


@router.post("/{customer_id}/enable")
async def enable_customer(
    customer_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """启用客户。"""

    customer = await CustomerService(db).enable(customer_id, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, await customer_body(customer, db), "客户已启用")


def main() -> None:
    """演示客户路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
