"""异步数据库连接与会话管理。"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.settings import settings


logger = logging.getLogger(__name__)


def create_engine_from_settings():
    """按全局配置创建 SQLAlchemy 异步引擎。"""

    logger.info("创建异步数据库引擎，意图=根据 DATABASE_URL 初始化数据库访问入口")
    return create_async_engine(settings.database_url, pool_pre_ping=True)


engine = create_engine_from_settings()
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_database_connection() -> None:
    """初始化数据库连接。"""

    logger.info("初始化数据库连接，意图=验证应用启动时数据库基础连通性")
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def close_database_connection() -> None:
    """释放数据库连接池资源。"""

    logger.info("释放数据库连接，意图=应用关闭时清理异步引擎资源")
    await engine.dispose()


async def check_database_connection() -> bool:
    """检查数据库连通性并返回布尔结果。"""

    logger.info("检查数据库连通性，意图=为健康检查提供真实数据库状态")
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text("SELECT 1"))
            return result.scalar_one() == 1
    except Exception:
        logger.exception("数据库连通性检查失败，意图=记录健康检查失败原因")
        return False


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 数据库会话依赖。"""

    logger.info("创建请求级数据库会话，意图=为 API 或服务层提供 AsyncSession")
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            from app.services.audit_service import SECURITY_AUDIT_FAILURE_SESSION_FLAG

            if session.info.get(SECURITY_AUDIT_FAILURE_SESSION_FLAG):
                logger.info("异常请求提交安全审计，意图=保留认证失败、防重放失败等追溯证据")
                await session.commit()
            else:
                logger.info("异常请求回滚事务，意图=避免业务异常留下半成品数据")
                await session.rollback()
            raise


async def _demo() -> None:
    """演示数据库连通性检查。"""

    connected = await check_database_connection()
    print({"database_connected": connected})


def main() -> None:
    """运行当前模块调用示例。"""

    import asyncio

    logging.basicConfig(level=logging.INFO)
    logger.info("运行数据库会话模块示例，意图=验证 SELECT 1 可执行")
    asyncio.run(_demo())


if __name__ == "__main__":
    main()
