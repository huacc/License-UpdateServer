"""Alembic 迁移环境配置。

本文件把 Alembic 与应用统一配置打通：
- 从 `app.settings.settings` 读取数据库连接串。
- 使用 `settings.sync_database_url` 转换为同步驱动连接串。
- 导入 `Base.metadata` 作为迁移元数据来源。
"""

from __future__ import annotations

import logging
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.infrastructure.database.base import Base
from app.infrastructure.database import models
from app.settings import settings


logger = logging.getLogger(__name__)
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
config.set_main_option("sqlalchemy.url", settings.sync_database_url)


def run_migrations_offline() -> None:
    """离线模式运行迁移。"""

    logger.info("运行 Alembic 离线迁移，意图=输出 SQL 而不创建数据库连接")
    context.configure(
        url=settings.sync_database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式运行迁移。"""

    logger.info("运行 Alembic 在线迁移，意图=使用统一配置连接数据库并执行版本迁移")
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


def main() -> None:
    """展示 Alembic 当前使用的同步连接串。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行 Alembic env 示例，意图=展示同步连接串")
    print(settings.sync_database_url)
    print(models.__name__)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
