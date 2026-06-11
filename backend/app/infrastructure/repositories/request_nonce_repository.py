"""防重放 nonce 仓储。"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import RequestReplayError
from app.infrastructure.database.models import RequestNonce
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class RequestNonceRepository(BaseRepository[RequestNonce]):
    """防重放 nonce 表基础仓储。"""

    model_type = RequestNonce

    async def cleanup_before(self, cutoff: datetime) -> int:
        """清理新鲜度窗口外的 nonce。"""

        logger.info("清理过期 nonce，意图=让窗口外 nonce 可遗忘并控制表大小")
        result = await self.session.execute(delete(RequestNonce).where(RequestNonce.seen_at < cutoff))
        await self.session.flush()
        return int(result.rowcount or 0)

    async def remember_once(self, instance_id: str, nonce: str, seen_at: datetime) -> RequestNonce:
        """记忆 nonce，重复时抛出重放错误。"""

        logger.info("写入 nonce 记忆，意图=依赖复合主键唯一约束拦截重放请求", extra={"instance_id": instance_id})
        entity = RequestNonce(instance_id=instance_id, nonce=nonce, seen_at=seen_at)
        try:
            async with self.session.begin_nested():
                self.session.add(entity)
                await self.session.flush()
        except IntegrityError as exc:
            logger.info("nonce 重复，意图=把唯一约束冲突映射为 SVC-3004", extra={"instance_id": instance_id})
            raise RequestReplayError() from exc
        return entity


def main() -> None:
    """演示防重放 nonce 仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行防重放 nonce 仓储示例，意图=确认仓储模型绑定")
    print(RequestNonceRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
