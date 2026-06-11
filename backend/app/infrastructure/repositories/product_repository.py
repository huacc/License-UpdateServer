"""产品与客户产品绑定仓储。"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from sqlalchemy import select

from app.infrastructure.database.models import CustomerProductBinding, Product
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class ProductRepository(BaseRepository[Product]):
    """产品表基础仓储。"""

    model_type = Product

    async def get_by_code(self, code: str) -> Product | None:
        """按产品编码读取产品记录。"""

        logger.info("按产品编码读取产品，意图=创建产品时做唯一性校验", extra={"product_code": code})
        result = await self.session.scalars(select(Product).where(Product.code == code))
        return result.first()

    async def search(self, *, keyword: str | None = None, status: str | None = None, limit: int = 100, offset: int = 0) -> Sequence[Product]:
        """按关键字和状态查询产品列表。"""

        logger.info("查询产品列表，意图=供管理面产品主数据页面分页展示", extra={"keyword": keyword, "status": status})
        statement = select(Product)
        if keyword:
            statement = statement.where(Product.name.contains(keyword) | Product.code.contains(keyword))
        if status:
            statement = statement.where(Product.status == status)
        result = await self.session.scalars(statement.order_by(Product.created_at.desc()).limit(limit).offset(offset))
        return result.all()


class CustomerProductBindingRepository(BaseRepository[CustomerProductBinding]):
    """客户产品绑定表基础仓储。"""

    model_type = CustomerProductBinding

    async def get_by_product_and_customer(self, product_id: str, end_customer_id: str) -> CustomerProductBinding | None:
        """按产品和最终客户读取绑定记录。"""

        logger.info(
            "读取客户产品绑定，意图=保证最终客户在同一产品下只有一条归属链",
            extra={"product_id": product_id, "end_customer_id": end_customer_id},
        )
        result = await self.session.scalars(
            select(CustomerProductBinding).where(
                CustomerProductBinding.product_id == product_id,
                CustomerProductBinding.end_customer_id == end_customer_id,
            )
        )
        return result.first()

    async def list_by_customer(self, end_customer_id: str) -> Sequence[CustomerProductBinding]:
        """读取最终客户绑定的全部产品关系。"""

        logger.info("读取客户产品绑定列表，意图=在客户台账展示已绑定产品数", extra={"end_customer_id": end_customer_id})
        result = await self.session.scalars(
            select(CustomerProductBinding)
            .where(CustomerProductBinding.end_customer_id == end_customer_id)
            .order_by(CustomerProductBinding.created_at.desc())
        )
        return result.all()


def main() -> None:
    """打印仓储绑定的 ORM 表名。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行产品仓储示例，意图=确认仓储模型绑定")
    print(ProductRepository.model_type.__tablename__, CustomerProductBindingRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
