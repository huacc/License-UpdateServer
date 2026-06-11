"""下载令牌仓储。"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select, update

from app.infrastructure.database.models import DownloadToken
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class DownloadTokenRepository(BaseRepository[DownloadToken]):
    """下载令牌表基础仓储。"""

    model_type = DownloadToken

    async def get_by_token_hash(self, token_hash: str) -> DownloadToken | None:
        """按下载令牌哈希读取记录。"""

        logger.info("按下载令牌哈希查询，意图=仅使用摘要校验一次性 download_token")
        result = await self.session.scalars(select(DownloadToken).where(DownloadToken.token_hash == token_hash))
        return result.first()

    async def add_token(
        self,
        *,
        token_hash: str,
        version_id: str,
        instance_id: str,
        expires_at: datetime,
    ) -> DownloadToken:
        """新增一次性下载令牌记录。"""

        logger.info("新增下载令牌，意图=只保存 download_token 哈希并绑定版本与实例", extra={"version_id": version_id})
        return await self.add(
            DownloadToken(
                token_hash=token_hash,
                version_id=version_id,
                instance_id=instance_id,
                expires_at=expires_at,
                used=False,
            )
        )

    async def consume_unused(self, token_hash: str) -> int:
        """原子消费未使用的下载令牌。"""

        logger.info("CAS 消费下载令牌，意图=保证 download_token 一次性使用")
        result = await self.session.execute(
            update(DownloadToken)
            .where(
                DownloadToken.token_hash == token_hash,
                DownloadToken.used.is_(False),
            )
            .values(used=True)
        )
        await self.session.flush()
        return int(result.rowcount or 0)


def main() -> None:
    """演示下载令牌仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行下载令牌仓储示例，意图=确认仓储模型绑定")
    print(DownloadTokenRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
