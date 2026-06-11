"""API 中间件注册入口。"""

from __future__ import annotations

import logging

from fastapi import FastAPI

from app.api.middleware.access_log import AccessLogMiddleware
from app.api.middleware.error_handler import ErrorHandlerMiddleware
from app.api.middleware.request_context import RequestContextMiddleware


logger = logging.getLogger(__name__)


def register_middlewares(app: FastAPI) -> None:
    """注册 P2 基础设施中间件。

    注册顺序说明：
    - Starlette 后添加的中间件更靠外层。
    - request_context 需要最先进入请求链路，因此最后注册。
    """

    logger.info("注册 API 中间件，意图=挂载错误处理、访问日志和 request_id 上下文")
    app.add_middleware(ErrorHandlerMiddleware)
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(RequestContextMiddleware)


def main() -> None:
    """演示中间件注册入口。"""

    logging.basicConfig(level=logging.INFO)
    print([ErrorHandlerMiddleware.__name__, AccessLogMiddleware.__name__, RequestContextMiddleware.__name__])


if __name__ == "__main__":
    main()
