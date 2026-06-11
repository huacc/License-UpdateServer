"""仓储基类。

本模块落实 P2.4：
- `BaseRepository` 提供异步 CRUD 基础能力。
- `AppendOnlyRepository` 仅允许追加和查询，用于审计等不可变表。
- 仓储层只做数据访问，不包含业务规则。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Generic, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.base import Base


logger = logging.getLogger(__name__)
ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """SQLAlchemy 异步仓储基类。"""

    model_type: type[ModelT]

    def __init__(self, session: AsyncSession, model_type: type[ModelT] | None = None) -> None:
        """初始化仓储实例。"""

        if model_type is not None:
            self.model_type = model_type
        if not hasattr(self, "model_type"):
            raise ValueError("仓储必须指定 model_type")
        self.session = session
        logger.info("初始化仓储，意图=绑定 AsyncSession 与 ORM 模型", extra={"model": self.model_type.__name__})

    async def get(self, primary_key: Any) -> ModelT | None:
        """按主键读取单条记录。"""

        logger.info("仓储按主键查询，意图=获取单条 ORM 记录", extra={"model": self.model_type.__name__})
        return await self.session.get(self.model_type, primary_key)

    async def list(self, *, limit: int = 100, offset: int = 0) -> Sequence[ModelT]:
        """分页读取记录列表。"""

        logger.info(
            "仓储分页查询，意图=读取 ORM 记录列表",
            extra={"model": self.model_type.__name__, "limit": limit, "offset": offset},
        )
        statement: Select[tuple[ModelT]] = select(self.model_type).limit(limit).offset(offset)
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def add(self, entity: ModelT) -> ModelT:
        """新增记录并 flush。"""

        logger.info("仓储新增记录，意图=把 ORM 对象加入当前事务", extra={"model": self.model_type.__name__})
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def update(self, entity: ModelT, **values: Any) -> ModelT:
        """更新 ORM 对象字段并 flush。"""

        logger.info("仓储更新记录，意图=修改 ORM 对象字段并保持在当前事务内", extra={"model": self.model_type.__name__})
        for field_name, field_value in values.items():
            setattr(entity, field_name, field_value)
        await self.session.flush()
        return entity

    async def delete(self, entity: ModelT) -> None:
        """删除 ORM 对象并 flush。"""

        logger.info("仓储删除记录，意图=执行基础数据访问层删除操作", extra={"model": self.model_type.__name__})
        await self.session.delete(entity)
        await self.session.flush()


class AppendOnlyRepository(Generic[ModelT]):
    """追加型仓储基类。

    该类刻意不提供 `update` 和 `delete` 方法，用于审计日志等不可变数据。
    """

    model_type: type[ModelT]

    def __init__(self, session: AsyncSession, model_type: type[ModelT] | None = None) -> None:
        """初始化追加型仓储。"""

        if model_type is not None:
            self.model_type = model_type
        if not hasattr(self, "model_type"):
            raise ValueError("追加型仓储必须指定 model_type")
        self.session = session
        logger.info("初始化追加型仓储，意图=为不可变表提供只追加访问", extra={"model": self.model_type.__name__})

    async def get(self, primary_key: Any) -> ModelT | None:
        """按主键读取单条不可变记录。"""

        logger.info("追加型仓储按主键查询，意图=读取审计等不可变记录", extra={"model": self.model_type.__name__})
        return await self.session.get(self.model_type, primary_key)

    async def list(self, *, limit: int = 100, offset: int = 0) -> Sequence[ModelT]:
        """分页读取不可变记录。"""

        logger.info(
            "追加型仓储分页查询，意图=读取不可变记录列表",
            extra={"model": self.model_type.__name__, "limit": limit, "offset": offset},
        )
        statement: Select[tuple[ModelT]] = select(self.model_type).limit(limit).offset(offset)
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def append(self, entity: ModelT) -> ModelT:
        """追加记录并 flush。"""

        logger.info("追加型仓储写入记录，意图=只新增不可变记录", extra={"model": self.model_type.__name__})
        self.session.add(entity)
        await self.session.flush()
        return entity


def main() -> None:
    """演示仓储基类名称。"""

    logging.basicConfig(level=logging.INFO)
    print(BaseRepository.__name__)
    print(AppendOnlyRepository.__name__)


if __name__ == "__main__":
    main()
