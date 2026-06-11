"""租约仓储。"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.infrastructure.database.models import Lease
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class LeaseRepository(BaseRepository[Lease]):
    """租约表基础仓储。"""

    model_type = Lease

    async def get_current(self, license_id: str) -> Lease | None:
        """读取指定 License 的当前租约。"""

        logger.info("读取当前租约，意图=获取最大 lease_version", extra={"license_id": license_id})
        result = await self.session.scalars(
            select(Lease)
            .where(Lease.license_id == license_id)
            .order_by(Lease.lease_version.desc())
            .limit(1)
        )
        return result.first()

    async def create_lease(
        self,
        *,
        lease_id: str,
        license_id: str,
        instance_id: str,
        lease_version: int,
        issued_at: datetime,
        lease_expires_at: datetime,
        server_time: datetime,
        status: str = "active",
    ) -> Lease:
        """插入指定版本租约。"""

        logger.info(
            "插入租约，意图=创建首租约或续租版本",
            extra={"license_id": license_id, "lease_version": lease_version},
        )
        lease = Lease(
            id=lease_id,
            license_id=license_id,
            instance_id=instance_id,
            lease_version=lease_version,
            issued_at=issued_at,
            lease_expires_at=lease_expires_at,
            server_time=server_time,
            status=status,
        )
        return await self.add(lease)

    async def create_next_or_current(
        self,
        *,
        lease_id: str,
        license_id: str,
        instance_id: str,
        lease_version: int,
        issued_at: datetime,
        lease_expires_at: datetime,
        server_time: datetime,
    ) -> Lease:
        """并发续租时插入下一版本，唯一冲突则返回当前版本。"""

        logger.info("插入下一版租约，意图=依赖唯一约束保证并发版本唯一", extra={"license_id": license_id})
        try:
            async with self.session.begin_nested():
                return await self.create_lease(
                    lease_id=lease_id,
                    license_id=license_id,
                    instance_id=instance_id,
                    lease_version=lease_version,
                    issued_at=issued_at,
                    lease_expires_at=lease_expires_at,
                    server_time=server_time,
                )
        except IntegrityError:
            logger.info("租约版本唯一约束冲突，意图=并发续租返回已落库当前版本", extra={"license_id": license_id})
            current = await self.get_current(license_id)
            if current is None:
                raise
            return current


def main() -> None:
    """演示租约仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行租约仓储示例，意图=确认仓储模型绑定")
    print(LeaseRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
