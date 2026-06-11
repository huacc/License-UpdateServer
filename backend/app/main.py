"""FastAPI 应用入口。

P0 阶段完成：
- 创建 FastAPI 实例。
- 挂载对客面与管理面双路由。
- 在 lifespan 中预留并执行数据库连接初始化与释放。

P2 阶段完成：
- 配置 structlog JSON 日志。
- 挂载 request_id、错误处理、访问日志三个中间件。
- OpsError 由错误处理中间件按对客面/管理面分别渲染。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from app.api.middleware import register_middlewares
from app.api.admin_v1.router import router as admin_v1_router
from app.api.contract_v1.router import router as contract_v1_router
from app.infrastructure.database.session import close_database_connection, init_database_connection
from app.modules.observability.logging import configure_logging


configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """应用生命周期管理。"""

    logger.info("应用启动，意图=初始化数据库连接并准备双 API 面服务")
    await init_database_connection()
    try:
        yield
    finally:
        logger.info("应用关闭，意图=释放数据库连接池资源")
        await close_database_connection()


app = FastAPI(
    title="MerqFin OPS Server",
    description="MerqFin 运维运营服务器后端 API",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(contract_v1_router)
app.include_router(admin_v1_router)
register_middlewares(app)


def main() -> None:
    """演示应用入口已挂载的路由。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行应用入口示例，意图=展示当前已挂载的路由")
    for route in app.routes:
        print(route.path)


if __name__ == "__main__":
    main()
