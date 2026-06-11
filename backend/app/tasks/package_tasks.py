"""升级包后台任务入口。

P8 阶段服务层已支持直接 finalize；本模块提供给 P9 API 层的 BackgroundTasks 轻量入口，
避免 API 层直接编排 checksum、manifest 和签名细节。
"""

from __future__ import annotations

import logging

from app.infrastructure.database.session import AsyncSessionLocal
from app.services.version_service import VersionService


logger = logging.getLogger(__name__)


async def finalize_version_package(version_id: str) -> None:
    """后台完成升级包 checksum 与 manifest 签名。"""

    logger.info("执行升级包后台任务，意图=为指定版本回写 checksum 和 signed_manifest", extra={"version_id": version_id})
    async with AsyncSessionLocal() as session:
        try:
            await VersionService(session).finalize_package(version_id)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("升级包后台任务失败，意图=记录 P8 finalize 失败原因", extra={"version_id": version_id})
            raise


def main() -> None:
    """演示后台任务函数名称。"""

    logging.basicConfig(level=logging.INFO)
    print(finalize_version_package.__name__)


if __name__ == "__main__":
    main()
