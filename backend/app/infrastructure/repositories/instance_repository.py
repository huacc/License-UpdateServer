"""实例仓储。"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from sqlalchemy import select

from app.infrastructure.database.models import Instance
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class InstanceRepository(BaseRepository[Instance]):
    """部署实例表基础仓储。"""

    model_type = Instance

    async def search(
        self,
        *,
        customer_id: str | None = None,
        product_id: str | None = None,
        environment: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[Instance]:
        """按客户、环境和状态过滤实例列表。"""

        logger.info(
            "检索实例列表，意图=为管理面实例台账提供分页过滤",
            extra={
                "customer_id": customer_id,
                "product_id": product_id,
                "environment": environment,
                "status": status,
                "limit": limit,
                "offset": offset,
            },
        )
        statement = select(Instance)
        if customer_id is not None:
            statement = statement.where(Instance.customer_id == customer_id)
        if product_id is not None:
            statement = statement.where(Instance.product_id == product_id)
        if environment is not None:
            statement = statement.where(Instance.environment == environment)
        if status is not None:
            statement = statement.where(Instance.status == status)
        statement = statement.order_by(Instance.created_at.desc()).limit(limit).offset(offset)
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def list_by_customer(self, customer_id: str, *, limit: int = 100, offset: int = 0) -> Sequence[Instance]:
        """读取指定客户下的实例列表。"""

        logger.info("按客户读取实例列表，意图=验证一个客户可绑定多个实例", extra={"customer_id": customer_id})
        return await self.search(customer_id=customer_id, limit=limit, offset=offset)


def main() -> None:
    """演示实例仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行实例仓储示例，意图=确认仓储模型绑定")
    print(InstanceRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
