"""License 仓储。"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select

from app.infrastructure.database.models import License
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class LicenseRepository(BaseRepository[License]):
    """License 表基础仓储。"""

    model_type = License

    async def list_by_instance(self, instance_id: str, *, limit: int = 100, offset: int = 0) -> Sequence[License]:
        """读取实例下的 License 列表。"""

        logger.info("按实例读取 License，意图=支持管理面实例详情追溯授权历史", extra={"instance_id": instance_id})
        result = await self.session.scalars(
            select(License)
            .where(License.instance_id == instance_id)
            .order_by(License.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return result.all()

    async def revoke(self, license_row: License, *, revoked_at: datetime, reason: str) -> License:
        """吊销 License 并 flush。"""

        logger.info("吊销 License，意图=设置服务端权威 revoked 状态", extra={"license_id": license_row.id})
        license_row.state = "revoked"
        license_row.revoked_at = revoked_at
        license_row.revoke_reason = reason
        await self.session.flush()
        return license_row


def main() -> None:
    """演示 License 仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行 License 仓储示例，意图=确认仓储模型绑定")
    print(LicenseRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
