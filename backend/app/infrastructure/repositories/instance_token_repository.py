"""实例凭据仓储。"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select

from app.infrastructure.database.models import InstanceToken
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class InstanceTokenRepository(BaseRepository[InstanceToken]):
    """实例 Bearer 凭据表基础仓储。"""

    model_type = InstanceToken

    async def get_by_token_hash(self, token_hash: str) -> InstanceToken | None:
        """按实例令牌哈希读取记录。"""

        logger.info("按实例令牌哈希查询，意图=仅使用摘要校验 Bearer instance_token")
        result = await self.session.scalars(select(InstanceToken).where(InstanceToken.token_hash == token_hash))
        return result.first()

    async def add_active_token(
        self,
        *,
        token_hash: str,
        instance_id: str,
        license_id: str,
        issued_at: datetime,
        rotated_from: str | None = None,
    ) -> InstanceToken:
        """新增 active 状态的实例凭据。"""

        logger.info("新增实例凭据，意图=只保存 instance_token 哈希", extra={"instance_id": instance_id})
        return await self.add(
            InstanceToken(
                token_hash=token_hash,
                instance_id=instance_id,
                license_id=license_id,
                status="active",
                issued_at=issued_at,
                rotated_from=rotated_from,
            )
        )

    async def mark_grace(self, token_hash: str, *, expires_at: datetime) -> InstanceToken | None:
        """把旧实例凭据标记为 grace。"""

        logger.info("标记旧实例凭据为 grace，意图=支持续租 token 轮换宽限")
        record = await self.get_by_token_hash(token_hash)
        if record is None:
            return None
        record.status = "grace"
        record.expires_at = expires_at
        await self.session.flush()
        return record

    async def revoke_for_instance(self, instance_id: str, *, revoked_at: datetime) -> int:
        """吊销指定实例的全部实例凭据。"""

        logger.info("吊销实例全部凭据，意图=License 吊销后旧 instance_token 立即失效", extra={"instance_id": instance_id})
        result = await self.session.scalars(
            select(InstanceToken).where(
                InstanceToken.instance_id == instance_id,
                InstanceToken.status != "revoked",
            )
        )
        records = result.all()
        for record in records:
            record.status = "revoked"
            record.revoked_at = revoked_at
        await self.session.flush()
        return len(records)

    async def revoke_for_license(self, license_id: str, *, revoked_at: datetime) -> int:
        """吊销指定 License 关联的全部实例凭据。"""

        logger.info("吊销 License 全部凭据，意图=为 P7 token 生命周期保留复用入口", extra={"license_id": license_id})
        result = await self.session.scalars(
            select(InstanceToken).where(
                InstanceToken.license_id == license_id,
                InstanceToken.status != "revoked",
            )
        )
        records = result.all()
        for record in records:
            record.status = "revoked"
            record.revoked_at = revoked_at
        await self.session.flush()
        return len(records)


def main() -> None:
    """演示实例凭据仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行实例凭据仓储示例，意图=确认仓储模型绑定")
    print(InstanceTokenRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
