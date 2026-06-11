"""管理面产品主数据接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_v1.schemas import ProductCreateRequest, ProductUpdateRequest
from app.api.middleware.request_context import get_request_id_from_request
from app.dependencies import current_admin
from app.infrastructure.database.models import Product
from app.infrastructure.database.session import get_db
from app.services.admin_auth_service import AdminPrincipal
from app.services.audit_service import AuditContext
from app.services.product_service import CreateProductCommand, ProductQuery, ProductService, UpdateProductCommand


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/products", tags=["admin_v1"])


def isoformat_utc(value: datetime | None) -> str | None:
    """格式化 UTC 时间文本。"""

    if value is None:
        return None
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def context_from_request(request: Request, principal: AdminPrincipal) -> AuditContext:
    """从请求生成审计上下文。"""

    logger.info("生成产品 API 审计上下文，意图=关联 request_id 与管理员")
    return AuditContext(request_id=get_request_id_from_request(request), operator=principal.username, ip=request.client.host if request.client else None)


def admin_response(request: Request, data: Any = None, message: str = "") -> dict[str, Any]:
    """生成管理面统一响应。"""

    return {"success": True, "data": data, "message": message, "requestId": get_request_id_from_request(request)}


def product_body(product: Product) -> dict[str, Any]:
    """转换产品 ORM 为管理面 camelCase 响应。"""

    logger.info("转换产品响应体，意图=输出 UI 约定字段")
    return {
        "id": product.id,
        "code": product.code,
        "name": product.name,
        "description": product.description,
        "status": product.status,
        "createdAt": isoformat_utc(product.created_at),
        "updatedAt": isoformat_utc(product.updated_at),
    }


@router.get("")
async def list_products(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
    keyword: str | None = None,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """产品列表。"""

    logger.info("调用产品列表 API，意图=分页筛选产品主数据", extra={"username": principal.username})
    items = await ProductService(db).list(ProductQuery(keyword=keyword, status=status, limit=limit, offset=offset))
    count_statement = select(func.count()).select_from(Product)
    if keyword:
        count_statement = count_statement.where(Product.name.contains(keyword) | Product.code.contains(keyword))
    if status:
        count_statement = count_statement.where(Product.status == status)
    total = int(await db.scalar(count_statement) or 0)
    return admin_response(request, {"items": [product_body(item) for item in items], "total": total, "page": offset // limit + 1, "pageSize": limit})


@router.post("")
async def create_product(
    payload: ProductCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """创建产品。"""

    logger.info("调用创建产品 API，意图=新增产品主数据", extra={"username": principal.username})
    product = await ProductService(db).create(
        CreateProductCommand(code=payload.code, name=payload.name, description=payload.description),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, product_body(product), "产品已创建")


@router.patch("/{product_id}")
@router.put("/{product_id}")
async def update_product(
    product_id: str,
    payload: ProductUpdateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """编辑产品。"""

    logger.info("调用编辑产品 API，意图=维护产品主数据", extra={"username": principal.username, "product_id": product_id})
    product = await ProductService(db).update(
        product_id,
        UpdateProductCommand(code=payload.code, name=payload.name, description=payload.description),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, product_body(product), "产品已更新")


@router.post("/{product_id}/disable")
async def disable_product(
    product_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """停用产品。"""

    logger.info("调用停用产品 API，意图=阻止后续绑定该产品", extra={"username": principal.username, "product_id": product_id})
    product = await ProductService(db).disable(product_id, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, product_body(product), "产品已停用")


@router.post("/{product_id}/enable")
async def enable_product(
    product_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """启用产品。"""

    logger.info("调用启用产品 API，意图=恢复产品绑定资格", extra={"username": principal.username, "product_id": product_id})
    product = await ProductService(db).enable(product_id, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, product_body(product), "产品已启用")


def main() -> None:
    """展示产品路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
