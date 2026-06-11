"""对客面请求审计上下文工具。"""

from __future__ import annotations

import logging

from fastapi import Request

from app.api.middleware.request_context import get_request_id_from_request
from app.services.audit_service import AuditContext


logger = logging.getLogger(__name__)


def audit_context_from_request(request: Request, *, params_digest: str | None = None) -> AuditContext:
    """从对客请求生成审计上下文。

    核心逻辑：
    - 对客面没有管理员用户名，统一使用 `api` 作为操作者来源。
    - 复用 request_id，便于把访问日志、错误响应和审计记录串联起来。
    - 只允许传入脱敏摘要，禁止把 token、授权码等明文写入审计。
    """

    logger.info("生成对客 API 审计上下文，意图=让鉴权失败和业务动作可追溯")
    return AuditContext(
        request_id=get_request_id_from_request(request),
        operator="api",
        ip=request.client.host if request.client else None,
        params_digest=params_digest,
    )


def main() -> None:
    """演示对客审计上下文工具名称。"""

    logging.basicConfig(level=logging.INFO)
    print(audit_context_from_request.__name__)


if __name__ == "__main__":
    main()
