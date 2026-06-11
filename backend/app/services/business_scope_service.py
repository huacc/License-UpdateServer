"""产品、最终客户与渠道/销售归属的业务归属服务。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ContractPayloadInvalidError, DisabledResourceConflictError, ResourceNotFoundError
from app.domain.value_objects.business_scope import (
    DEFAULT_OWNER_CUSTOMER_ID,
    DEFAULT_OWNER_CUSTOMER_NAME,
    DEFAULT_PRODUCT_CODE,
    DEFAULT_PRODUCT_ID,
    DEFAULT_PRODUCT_NAME,
    CustomerType,
    owner_customer_type_values,
)
from app.infrastructure.database.models import Customer, CustomerProductBinding, Product
from app.infrastructure.repositories.product_repository import CustomerProductBindingRepository, ProductRepository


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BusinessScope:
    """产品授权链路的解析结果。"""

    product: Product
    end_customer: Customer
    owner_customer: Customer | None
    binding: CustomerProductBinding


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一业务归属默认数据时间戳")
    return datetime.now(UTC)


class BusinessScopeService:
    """业务归属应用服务。

    该服务负责集中维护“产品 -> 最终客户 -> 渠道/销售归属”的规则。实例创建、
    License 签发和版本发布只调用这里的解析结果，避免各服务自行拼装归属链。
    """

    def __init__(self, session: AsyncSession) -> None:
        """初始化业务归属服务。"""

        logger.info("初始化业务归属服务，意图=绑定产品仓储与客户产品绑定仓储")
        self.session = session
        self.product_repository = ProductRepository(session)
        self.binding_repository = CustomerProductBindingRepository(session)

    async def ensure_default_records(self) -> tuple[Product, Customer]:
        """确保默认产品和默认直销归属方存在。"""

        logger.info("确保默认产品和默认直销归属存在，意图=兼容旧数据和未显式传产品的接口")
        product = await self.session.get(Product, DEFAULT_PRODUCT_ID)
        now = utc_now()
        if product is None:
            product = Product(
                id=DEFAULT_PRODUCT_ID,
                code=DEFAULT_PRODUCT_CODE,
                name=DEFAULT_PRODUCT_NAME,
                description="系统默认产品，用于兼容历史客户、实例、License 与版本数据。",
                status="active",
                created_at=now,
                updated_at=now,
            )
            self.session.add(product)
            await self.session.flush()

        owner = await self.session.get(Customer, DEFAULT_OWNER_CUSTOMER_ID)
        if owner is None:
            owner = Customer(
                id=DEFAULT_OWNER_CUSTOMER_ID,
                name=DEFAULT_OWNER_CUSTOMER_NAME,
                customer_type=CustomerType.SALES.value,
                status="active",
                note="系统默认直销归属方，用于兼容未指定渠道或销售的最终客户。",
                created_at=now,
                updated_at=now,
            )
            self.session.add(owner)
            await self.session.flush()
        return product, owner

    async def get_active_product(self, product_id: str | None = None) -> Product:
        """读取可用产品，未传入时返回默认产品。"""

        actual_product_id = product_id or DEFAULT_PRODUCT_ID
        logger.info("读取可用产品，意图=为实例、License 或版本绑定产品维度", extra={"product_id": actual_product_id})
        if actual_product_id == DEFAULT_PRODUCT_ID:
            product, _ = await self.ensure_default_records()
            return product
        product = await self.session.get(Product, actual_product_id)
        if product is None:
            raise ResourceNotFoundError(message="产品不存在")
        if product.status != "active":
            raise DisabledResourceConflictError(message="产品已停用，不能继续绑定实例、License 或版本")
        return product

    async def ensure_customer_product_binding(self, product_id: str | None, end_customer_id: str) -> BusinessScope:
        """确保最终客户与产品存在绑定关系，并返回完整归属链。"""

        logger.info(
            "确保客户产品绑定，意图=建立产品、最终客户、渠道/销售与授权记录的追溯链",
            extra={"product_id": product_id, "end_customer_id": end_customer_id},
        )
        product = await self.get_active_product(product_id)
        _, default_owner = await self.ensure_default_records()
        end_customer = await self.session.get(Customer, end_customer_id)
        if end_customer is None:
            raise ResourceNotFoundError(message="最终客户不存在")
        if end_customer.status != "active":
            raise DisabledResourceConflictError(message="最终客户已停用，不能绑定产品")
        if end_customer.customer_type != CustomerType.END_CUSTOMER.value:
            raise ContractPayloadInvalidError(message="只有最终客户可以绑定产品、实例和 License")

        owner_customer: Customer | None = default_owner
        if end_customer.parent_customer_id:
            owner_customer = await self.session.get(Customer, end_customer.parent_customer_id)
            if owner_customer is None:
                raise ResourceNotFoundError(message="最终客户绑定的渠道或销售不存在")
            if owner_customer.customer_type not in owner_customer_type_values():
                raise ContractPayloadInvalidError(message="最终客户只能绑定到渠道或销售")
            if owner_customer.status != "active":
                raise DisabledResourceConflictError(message="最终客户绑定的渠道或销售已停用")

        binding = await self.binding_repository.get_by_product_and_customer(product.id, end_customer.id)
        now = utc_now()
        if binding is None:
            binding = CustomerProductBinding(
                id=f"cpb_{uuid4().hex[:24]}",
                product_id=product.id,
                end_customer_id=end_customer.id,
                owner_customer_id=owner_customer.id if owner_customer is not None else None,
                status="active",
                created_at=now,
                updated_at=now,
            )
            self.session.add(binding)
            await self.session.flush()
        elif binding.owner_customer_id != (owner_customer.id if owner_customer is not None else None) or binding.status != "active":
            binding.owner_customer_id = owner_customer.id if owner_customer is not None else None
            binding.status = "active"
            binding.updated_at = now
            await self.session.flush()
        return BusinessScope(product=product, end_customer=end_customer, owner_customer=owner_customer, binding=binding)


def main() -> None:
    """展示业务归属服务类名。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行业务归属服务示例，意图=确认服务可导入")
    print(BusinessScopeService.__name__)


if __name__ == "__main__":
    main()
