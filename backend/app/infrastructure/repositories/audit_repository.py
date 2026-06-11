"""审计仓储。

审计日志是 append-only 表，本仓储刻意不提供 update/delete 方法。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select

from app.infrastructure.database.models import AuditLog
from app.infrastructure.repositories.base import AppendOnlyRepository


logger = logging.getLogger(__name__)


class AuditRepository(AppendOnlyRepository[AuditLog]):
    """审计日志追加型仓储。"""

    model_type = AuditLog

    async def search(
        self,
        *,
        customer_id: str | None = None,
        instance_id: str | None = None,
        license_id: str | None = None,
        version_id: str | None = None,
        action: str | None = None,
        result: str | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[AuditLog]:
        """按客户、实例、动作、结果和时间范围检索审计日志。"""

        logger.info(
            "检索审计日志，意图=按追溯对象和时间窗口查询 append-only 记录",
            extra={
                "customer_id": customer_id,
                "instance_id": instance_id,
                "license_id": license_id,
                "version_id": version_id,
                "action": action,
                "result": result,
                "limit": limit,
                "offset": offset,
            },
        )
        statement = select(AuditLog)
        if customer_id is not None:
            statement = statement.where(AuditLog.customer_id == customer_id)
        if instance_id is not None:
            statement = statement.where(AuditLog.instance_id == instance_id)
        if license_id is not None:
            statement = statement.where(AuditLog.license_id == license_id)
        if version_id is not None:
            statement = statement.where(AuditLog.version_id == version_id)
        if action is not None:
            statement = statement.where(AuditLog.action == action)
        if result is not None:
            statement = statement.where(AuditLog.result == result)
        if occurred_from is not None:
            statement = statement.where(AuditLog.occurred_at >= occurred_from)
        if occurred_to is not None:
            statement = statement.where(AuditLog.occurred_at <= occurred_to)
        statement = statement.order_by(AuditLog.occurred_at.desc()).limit(limit).offset(offset)
        query_result = await self.session.execute(statement)
        return query_result.scalars().all()


def main() -> None:
    """演示审计仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行审计仓储示例，意图=确认 append-only 仓储模型绑定")
    print(AuditRepository.model_type.__tablename__)
    print(hasattr(AuditRepository, "update"), hasattr(AuditRepository, "delete"))


if __name__ == "__main__":
    main()
