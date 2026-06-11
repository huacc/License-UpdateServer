"""产品主数据服务。"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ContractPayloadInvalidError, DisabledResourceConflictError, ResourceNotFoundError
from app.infrastructure.database.models import Product
from app.infrastructure.repositories.product_repository import ProductRepository
from app.services.audit_service import AuditContext
from app.services.business_scope_service import BusinessScopeService


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CreateProductCommand:
    """创建产品命令。"""

    code: str
    name: str
    description: str | None = None


@dataclass(frozen=True)
class UpdateProductCommand:
    """编辑产品命令。"""

    code: str | None = None
    name: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class ProductQuery:
    """产品列表查询条件。"""

    keyword: str | None = None
    status: str | None = None
    limit: int = 100
    offset: int = 0


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一产品主数据更新时间")
    return datetime.now(UTC)


def _normalize_product_code(code: str) -> str:
    """规范化产品编码。"""

    logger.info("规范化产品编码，意图=保证产品编码适合作为 API 与台账筛选字段")
    normalized = code.strip().lower()
    if not normalized or not normalized.replace("-", "").replace("_", "").isalnum():
        raise ContractPayloadInvalidError(message="产品编码只能包含字母、数字、下划线或短横线")
    return normalized


class ProductService:
    """产品主数据应用服务。"""

    def __init__(self, session: AsyncSession) -> None:
        """初始化产品服务。"""

        logger.info("初始化产品服务，意图=绑定产品仓储与默认业务归属服务")
        self.session = session
        self.repository = ProductRepository(session)
        self.scope_service = BusinessScopeService(session)

    async def create(self, command: CreateProductCommand, *, context: AuditContext | None = None) -> Product:
        """创建产品。"""

        logger.info("创建产品，意图=新增可被实例、License 和版本引用的产品主数据", extra={"product_code": command.code})
        code = _normalize_product_code(command.code)
        existing = await self.repository.get_by_code(code)
        if existing is not None:
            raise ContractPayloadInvalidError(message="产品编码已存在")
        now = utc_now()
        product = Product(
            id=f"prod_{uuid4().hex[:24]}",
            code=code,
            name=command.name,
            description=command.description,
            status="active",
            created_at=now,
            updated_at=now,
        )
        return await self.repository.add(product)

    async def update(self, product_id: str, command: UpdateProductCommand, *, context: AuditContext | None = None) -> Product:
        """编辑产品。"""

        logger.info("编辑产品，意图=维护产品名称、编码和说明", extra={"product_id": product_id})
        product = await self.repository.get(product_id)
        if product is None:
            raise ResourceNotFoundError(message="产品不存在")
        values: dict[str, object] = {"updated_at": utc_now()}
        if command.code is not None:
            code = _normalize_product_code(command.code)
            existing = await self.repository.get_by_code(code)
            if existing is not None and existing.id != product_id:
                raise ContractPayloadInvalidError(message="产品编码已存在")
            values["code"] = code
        if command.name is not None:
            values["name"] = command.name
        if command.description is not None:
            values["description"] = command.description
        return await self.repository.update(product, **values)

    async def disable(self, product_id: str, *, context: AuditContext | None = None) -> Product:
        """停用产品。"""

        logger.info("停用产品，意图=阻止后续实例、License 和版本继续绑定该产品", extra={"product_id": product_id})
        product = await self.repository.get(product_id)
        if product is None:
            raise ResourceNotFoundError(message="产品不存在")
        if product.status == "disabled":
            raise DisabledResourceConflictError(message="产品已停用")
        return await self.repository.update(product, status="disabled", updated_at=utc_now())

    async def enable(self, product_id: str, *, context: AuditContext | None = None) -> Product:
        """启用产品。"""

        logger.info("启用产品，意图=恢复产品后续绑定资格", extra={"product_id": product_id})
        product = await self.repository.get(product_id)
        if product is None:
            raise ResourceNotFoundError(message="产品不存在")
        return await self.repository.update(product, status="active", updated_at=utc_now())

    async def get(self, product_id: str) -> Product:
        """读取产品详情。"""

        logger.info("读取产品详情，意图=供管理面产品页面和下拉选择复用", extra={"product_id": product_id})
        product = await self.repository.get(product_id)
        if product is None:
            raise ResourceNotFoundError(message="产品不存在")
        return product

    async def list(self, query: ProductQuery | None = None) -> Sequence[Product]:
        """读取产品列表。"""

        logger.info("读取产品列表，意图=供产品管理页面分页展示")
        await self.scope_service.ensure_default_records()
        actual_query = query or ProductQuery()
        return await self.repository.search(
            keyword=actual_query.keyword,
            status=actual_query.status,
            limit=actual_query.limit,
            offset=actual_query.offset,
        )


def main() -> None:
    """展示产品服务命令结构。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行产品服务示例，意图=展示创建产品命令")
    print(CreateProductCommand(code="merqfin", name="MerqFin"))


if __name__ == "__main__":
    main()
