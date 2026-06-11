"""授权码仓储。"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select, update

from app.infrastructure.database.models import ActivationCode
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class ActivationCodeRepository(BaseRepository[ActivationCode]):
    """授权码表基础仓储。"""

    model_type = ActivationCode

    async def get_by_code_hash(self, code_hash: str) -> ActivationCode | None:
        """按授权码哈希读取记录。"""

        logger.info("按授权码哈希查询，意图=仅使用摘要校验 activation_code")
        result = await self.session.scalars(select(ActivationCode).where(ActivationCode.code_hash == code_hash))
        return result.first()

    async def consume_unused(self, code_hash: str, *, used_at: datetime) -> int:
        """原子 CAS 消费未使用授权码。"""

        logger.info("CAS 消费授权码，意图=保证并发激活同码只有一次成功")
        result = await self.session.execute(
            update(ActivationCode)
            .where(
                ActivationCode.code_hash == code_hash,
                ActivationCode.status == "unused",
            )
            .values(status="used", used_at=used_at)
        )
        await self.session.flush()
        return int(result.rowcount or 0)

    async def reset_for_reactivation(self, code_hash: str, *, instance_id: str, reset_at: datetime) -> ActivationCode | None:
        """重置授权码为可重新激活状态。"""

        logger.info("重置授权码，意图=支持凭授权码重新激活换取新 instance_token", extra={"instance_id": instance_id})
        record = await self.get_by_code_hash(code_hash)
        if record is None or record.instance_id != instance_id:
            return None
        record.status = "unused"
        record.used_at = None
        await self.session.flush()
        return record


def main() -> None:
    """演示授权码仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行授权码仓储示例，意图=确认仓储模型绑定")
    print(ActivationCodeRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
