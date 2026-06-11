"""结构化访问日志中间件。

本模块落实 P2.3 的访问日志要求，所有访问日志通过 structlog 输出 JSON，并复用
P2.1 的脱敏规则。
"""

from __future__ import annotations

import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from app.api.middleware.request_context import get_request_id_from_request
from app.modules.observability.logging import get_logger, sanitize_for_log


logger = logging.getLogger(__name__)
access_logger = get_logger("mc_ops.access")


def client_ip(request: Request) -> str:
    """读取客户端 IP。"""

    logger.info("读取客户端 IP，意图=为访问日志和后续审计提供来源地址")
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",", maxsplit=1)[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def safe_query_params(request: Request) -> dict[str, object]:
    """脱敏查询参数。"""

    logger.info("脱敏查询参数，意图=避免凭据出现在访问日志")
    return sanitize_for_log(dict(request.query_params))


def safe_headers(request: Request) -> dict[str, object]:
    """脱敏少量诊断所需请求头。"""

    logger.info("脱敏访问日志请求头，意图=只保留排障必要字段且隐藏授权信息")
    selected = {
        "user_agent": request.headers.get("user-agent", ""),
        "authorization": request.headers.get("authorization", ""),
    }
    return sanitize_for_log(selected)


class AccessLogMiddleware(BaseHTTPMiddleware):
    """输出结构化访问日志的中间件。"""

    def __init__(self, app: ASGIApp) -> None:
        """初始化访问日志中间件。"""

        logger.info("初始化访问日志中间件，意图=记录 API 请求状态与耗时")
        super().__init__(app)

    async def dispatch(self, request: Request, call_next) -> Response:
        """记录请求访问日志。"""

        started_at = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        request_id = get_request_id_from_request(request)
        access_logger.info(
            "http_access",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            query=safe_query_params(request),
            status_code=response.status_code,
            duration_ms=duration_ms,
            client_ip=client_ip(request),
            headers=safe_headers(request),
        )
        return response


def main() -> None:
    """演示访问日志模块常量。"""

    logging.basicConfig(level=logging.INFO)
    print("mc_ops.access")


if __name__ == "__main__":
    main()
