"""SQLAlchemy 声明式基类。"""

from __future__ import annotations

import logging

from sqlalchemy.orm import DeclarativeBase


logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """所有 ORM 模型的声明式基类。

    P0 阶段只定义基类；具体 12 张表模型将在 P1 阶段加入。
    """


def main() -> None:
    """演示 ORM 基类已可导入。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行 ORM 基类示例，意图=确认 Base 类型可被 Alembic/模型复用")
    print(Base)


if __name__ == "__main__":
    main()
