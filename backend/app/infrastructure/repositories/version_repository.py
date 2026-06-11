"""版本仓储。"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from sqlalchemy import func, select

from app.infrastructure.database.models import Version
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class VersionRepository(BaseRepository[Version]):
    """版本表基础仓储。"""

    model_type = Version

    async def get_max_release_sequence(self) -> int:
        """读取当前最大 release_sequence。"""

        logger.info("读取最大 release_sequence，意图=为新版本分配全局单调发布序号")
        result = await self.session.scalar(select(func.max(Version.release_sequence)))
        return int(result or 0)

    async def get_by_version(self, version: str, *, platform: str | None = None, product_id: str | None = None) -> Version | None:
        """按版本号和可选平台读取版本记录。"""

        logger.info(
            "按版本号读取版本记录，意图=下载授权和发布去重使用",
            extra={"version": version, "platform": platform, "product_id": product_id},
        )
        statement = select(Version).where(Version.version == version)
        if platform is not None:
            statement = statement.where(Version.platform == platform)
        if product_id is not None:
            statement = statement.where(Version.product_id == product_id)
        result = await self.session.scalars(statement)
        return result.first()

    async def list_published(self, *, platform: str, channel: str, product_id: str | None = None) -> Sequence[Version]:
        """读取指定平台与通道的已发布版本。"""

        logger.info(
            "读取已发布版本，意图=供检查更新按产品、平台和通道过滤",
            extra={"platform": platform, "channel": channel, "product_id": product_id},
        )
        statement = select(Version).where(
            Version.state == "published",
            Version.platform == platform,
            Version.channel == channel,
        )
        if product_id is not None:
            statement = statement.where(Version.product_id == product_id)
        result = await self.session.scalars(statement)
        return result.all()

    async def mark_state(self, version_row: Version, state: str) -> Version:
        """更新版本状态并 flush。"""

        logger.info("更新版本状态，意图=落实 draft/processing/ready/published/archived 状态机", extra={"state": state})
        version_row.state = state
        await self.session.flush()
        return version_row


def main() -> None:
    """演示版本仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行版本仓储示例，意图=确认仓储模型绑定")
    print(VersionRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
