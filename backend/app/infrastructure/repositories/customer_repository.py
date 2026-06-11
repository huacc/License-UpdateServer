"""客户仓储。"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from sqlalchemy import select

from app.infrastructure.database.models import Customer
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class CustomerRepository(BaseRepository[Customer]):
    """客户表基础仓储。"""

    model_type = Customer

    async def search(
        self,
        *,
        keyword: str | None = None,
        status: str | None = None,
        customer_type: str | None = None,
        parent_customer_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[Customer]:
        """按名称关键字与状态过滤客户列表。"""

        logger.info(
            "检索客户列表，意图=为管理面客户台账提供分页过滤",
            extra={
                "keyword": keyword,
                "status": status,
                "customer_type": customer_type,
                "parent_customer_id": parent_customer_id,
                "limit": limit,
                "offset": offset,
            },
        )
        statement = select(Customer)
        if keyword:
            statement = statement.where(Customer.name.contains(keyword) | Customer.contact.contains(keyword))
        if status:
            statement = statement.where(Customer.status == status)
        if customer_type:
            statement = statement.where(Customer.customer_type == customer_type)
        if parent_customer_id:
            statement = statement.where(Customer.parent_customer_id == parent_customer_id)
        statement = statement.order_by(Customer.created_at.desc()).limit(limit).offset(offset)
        result = await self.session.execute(statement)
        return result.scalars().all()


def main() -> None:
    """演示客户仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行客户仓储示例，意图=确认仓储模型绑定")
    print(CustomerRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
