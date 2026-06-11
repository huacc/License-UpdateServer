"""统一错误处理中间件。

本模块落实 P2.3：
- `OpsError` 在对客面渲染为契约 §8 格式。
- `OpsError` 在管理面渲染为 UI/后端详设约定的 camelCase 错误结构。
- 未预期异常统一转为内部错误，避免泄露堆栈。
"""

from __future__ import annotations

import logging
from http import HTTPStatus

from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.api.middleware.request_context import get_request_id_from_request
from app.core.exceptions import AdminAuthenticationError, OpsError, ResourceNotFoundError, SystemInternalError


logger = logging.getLogger(__name__)

ADMIN_API_PREFIX = "/admin/api/v1"


def is_admin_request(request: Request) -> bool:
    """判断请求是否属于管理面。"""

    logger.info("判断 API 面，意图=决定错误响应格式", extra={"path": request.url.path})
    return request.url.path.startswith(ADMIN_API_PREFIX)


def render_ops_error(request: Request, exc: OpsError) -> JSONResponse:
    """把 OpsError 渲染为对应 API 面的 JSON 响应。"""

    request_id = get_request_id_from_request(request)
    logger.info(
        "渲染业务错误响应，意图=按 API 面输出契约或管理格式",
        extra={"request_id": request_id, "error_code": exc.error_code, "path": request.url.path},
    )
    if is_admin_request(request):
        return JSONResponse(status_code=exc.http_status, content=exc.to_admin_body(request_id))
    return JSONResponse(status_code=exc.http_status, content=exc.to_contract_body())


def map_http_exception(exc: StarletteHTTPException) -> OpsError:
    """把 Starlette HTTPException 转换为 OpsError。"""

    logger.info("转换 HTTPException，意图=统一 404/401 等框架错误响应结构")
    if exc.status_code == int(HTTPStatus.NOT_FOUND):
        return ResourceNotFoundError(message="资源不存在")
    if exc.status_code == int(HTTPStatus.UNAUTHORIZED):
        return AdminAuthenticationError(message="管理员认证失败")
    return OpsError(
        message=str(exc.detail),
        error_code=f"OPS-{exc.status_code:04d}",
        http_status=exc.status_code,
        suggested_action="请检查请求路径、方法或认证状态后重试",
    )


class ErrorHandlerMiddleware(BaseHTTPMiddleware):
    """捕获可预期异常并输出统一错误体的中间件。"""

    def __init__(self, app: ASGIApp) -> None:
        """初始化错误处理中间件。"""

        logger.info("初始化错误处理中间件，意图=统一渲染 OpsError 与框架 HTTP 错误")
        super().__init__(app)

    async def dispatch(self, request: Request, call_next) -> Response:
        """执行请求并捕获异常。"""

        try:
            return await call_next(request)
        except OpsError as exc:
            return render_ops_error(request, exc)
        except StarletteHTTPException as exc:
            return render_ops_error(request, map_http_exception(exc))
        except Exception as exc:
            logger.exception(
                "捕获未预期异常，意图=避免堆栈泄露并返回统一内部错误",
                extra={"path": request.url.path, "exception_type": type(exc).__name__},
            )
            return render_ops_error(request, SystemInternalError())


def main() -> None:
    """演示管理面路径判断。"""

    logging.basicConfig(level=logging.INFO)
    print(ADMIN_API_PREFIX)


if __name__ == "__main__":
    main()
