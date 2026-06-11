"""请求上下文中间件。

本模块落实 P2.3 的 request_id 注入要求，保证每个请求都有可追踪 ID，并把该 ID
绑定到结构化日志上下文。
"""

from __future__ import annotations

import logging
import re
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from app.modules.observability.logging import bind_request_id, clear_request_context


logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"
REQUEST_ID_STATE_KEY = "request_id"
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{8,80}$")


def generate_request_id() -> str:
    """生成服务端 request_id。"""

    logger.info("生成 request_id，意图=为无上游追踪 ID 的请求创建链路标识")
    return f"req_{secrets.token_hex(16)}"


def normalize_request_id(raw_request_id: str | None) -> str:
    """规范化上游传入的 request_id。

    核心逻辑：
    - 合法的上游 ID 可复用，便于网关与后端串联排障。
    - 不合法或过长的 ID 直接丢弃，避免日志注入。
    """

    logger.info("规范化 request_id，意图=复用可信上游 ID 并阻断异常输入")
    if raw_request_id and REQUEST_ID_PATTERN.fullmatch(raw_request_id):
        return raw_request_id
    return generate_request_id()


class RequestContextMiddleware(BaseHTTPMiddleware):
    """为每个请求注入 request_id 的中间件。"""

    def __init__(self, app: ASGIApp) -> None:
        """初始化 request_id 中间件。"""

        logger.info("初始化请求上下文中间件，意图=为 API 请求建立日志上下文")
        super().__init__(app)

    async def dispatch(self, request: Request, call_next) -> Response:
        """处理单个请求的 request_id 生命周期。"""

        request_id = normalize_request_id(request.headers.get(REQUEST_ID_HEADER))
        setattr(request.state, REQUEST_ID_STATE_KEY, request_id)
        bind_request_id(request_id)
        logger.info(
            "注入请求上下文，意图=让日志、错误响应和审计共享 request_id",
            extra={"request_id": request_id, "path": request.url.path},
        )
        try:
            response = await call_next(request)
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            clear_request_context()


def get_request_id_from_request(request: Request) -> str:
    """从请求对象读取 request_id，缺失时生成兜底值。"""

    logger.info("读取请求对象中的 request_id，意图=供响应包络和错误处理中间件复用")
    value = getattr(request.state, REQUEST_ID_STATE_KEY, None)
    if isinstance(value, str) and value:
        return value
    return generate_request_id()


def main() -> None:
    """演示 request_id 生成。"""

    logging.basicConfig(level=logging.INFO)
    print(generate_request_id())


if __name__ == "__main__":
    main()
