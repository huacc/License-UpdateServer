"""启动自检辅助模块。

P1 阶段只检查数据库连通性和 ORM 表元数据数量，后续阶段会补充存储、keystore 等检查。
"""

from __future__ import annotations

import asyncio
import json
import logging

from app.infrastructure.database.base import Base
from app.infrastructure.database.session import check_database_connection
from app.infrastructure.database import models


logger = logging.getLogger(__name__)


async def run_bootstrap_health_checks() -> dict[str, object]:
    """运行 P1 启动自检。

    核心逻辑：
    - 真实执行数据库 `SELECT 1` 连通性检查。
    - 读取 ORM metadata 表数量，确认模型已被导入收集。
    """

    logger.info("运行启动自检，意图=验证数据库连通性与 ORM 元数据加载状态")
    database_connected = await check_database_connection()
    table_names = sorted(Base.metadata.tables.keys())
    return {
        "database_connected": database_connected,
        "model_module": models.__name__,
        "model_table_count": len(table_names),
        "model_tables": table_names,
    }


def main() -> None:
    """命令行入口。"""

    logging.basicConfig(level=logging.INFO)
    result = asyncio.run(run_bootstrap_health_checks())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
