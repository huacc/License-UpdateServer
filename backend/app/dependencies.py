"""FastAPI 依赖注入入口。

本模块落实 P4.4：
- `get_db` 继续复用 P0 数据库会话依赖。
- `current_admin` 从管理面会话解析管理员。
- `verify_api_credential` 从对客 Bearer 凭据解析实例身份。
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AdminAuthenticationError
from app.api.contract_v1.context import audit_context_from_request
from app.infrastructure.database.session import get_db
from app.modules.security.api_auth import extract_bearer_token
from app.services.admin_auth_service import AdminAuthService, AdminPrincipal
from app.services.api_auth_service import ApiAuthService, InstanceCredential


logger = logging.getLogger(__name__)
ADMIN_SESSION_COOKIE_NAME = "mc_ops_session"


def get_admin_session_token(request: Request) -> str:
    """从管理面请求中提取会话令牌。"""

    logger.info("提取管理面会话令牌，意图=支持 Cookie 或 Authorization Bearer 两种承载方式")
    cookie_token = request.cookies.get(ADMIN_SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    authorization = request.headers.get("authorization")
    try:
        return extract_bearer_token(authorization)
    except Exception as exc:
        raise AdminAuthenticationError(message="缺少管理员会话") from exc


def build_admin_auth_service(db: AsyncSession) -> AdminAuthService:
    """创建管理员认证服务。"""

    logger.info("创建管理员认证服务依赖，意图=让管理面接口复用统一会话校验")
    return AdminAuthService(db)


def build_api_auth_service(db: AsyncSession) -> ApiAuthService:
    """创建对客鉴权服务。"""

    logger.info("创建对客鉴权服务依赖，意图=让 contract_v1 接口复用统一 Bearer 校验")
    return ApiAuthService(db)


async def current_admin(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminPrincipal:
    """管理面当前管理员依赖。"""

    logger.info("执行 current_admin 依赖，意图=保护管理面端点")
    token = get_admin_session_token(request)
    return await build_admin_auth_service(db).validate_session(token)


async def verify_api_credential(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> InstanceCredential:
    """对客面 Bearer 凭据依赖。"""

    logger.info("执行 verify_api_credential 依赖，意图=保护对客接口")
    return await build_api_auth_service(db).verify_instance_token_from_authorization(
        request.headers.get("authorization"),
        context=audit_context_from_request(request, params_digest="credential=instance_token; dependency=verify_api_credential"),
    )


def main() -> None:
    """演示依赖模块暴露的对象。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行依赖模块示例，意图=展示 P4 阶段已暴露鉴权依赖")
    print(get_db)
    print(current_admin)
    print(verify_api_credential)


if __name__ == "__main__":
    main()
