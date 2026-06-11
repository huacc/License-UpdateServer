"""管理面认证接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_v1.schemas import ChangePasswordRequest, LoginRequest
from app.api.middleware.request_context import get_request_id_from_request
from app.dependencies import ADMIN_SESSION_COOKIE_NAME, current_admin, get_admin_session_token
from app.infrastructure.database.session import get_db
from app.services.admin_auth_service import AdminAuthService, AdminPrincipal


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["admin_v1"])


def isoformat_utc(value: datetime) -> str:
    """格式化 UTC 时间文本。"""

    logger.info("格式化管理员认证时间，意图=输出会话过期时间")
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def admin_response(request: Request, data: Any = None, message: str = "") -> dict[str, Any]:
    """生成管理面统一成功响应。"""

    logger.info("生成管理面认证响应，意图=保持 UI 约定包络")
    return {"success": True, "data": data, "message": message, "requestId": get_request_id_from_request(request)}


@router.post("/login")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """管理员登录。"""

    logger.info("调用管理员登录 API，意图=签发服务端会话并设置 Cookie")
    result = await AdminAuthService(db).login(payload.username, payload.password, request_id=get_request_id_from_request(request))
    await db.commit()
    response.set_cookie(
        ADMIN_SESSION_COOKIE_NAME,
        result.session_token,
        httponly=True,
        samesite="lax",
    )
    return admin_response(
        request,
        {
            "username": result.username,
            "sessionToken": result.session_token,
            "expiresAt": isoformat_utc(result.expires_at),
        },
        "登录成功",
    )


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """管理员登出。"""

    logger.info("调用管理员登出 API，意图=撤销当前会话", extra={"username": principal.username})
    await AdminAuthService(db).logout(get_admin_session_token(request))
    await db.commit()
    response.delete_cookie(ADMIN_SESSION_COOKIE_NAME)
    return admin_response(request, {"username": principal.username}, "登出成功")


@router.get("/me")
async def me(
    request: Request,
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """读取当前管理员会话。"""

    logger.info("调用管理员当前会话 API，意图=为前端真实联调校验登录态", extra={"username": principal.username})
    return admin_response(request, {"username": principal.username}, "会话有效")


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """修改管理员密码。"""

    logger.info("调用管理员改密 API，意图=更新密码并撤销旧会话", extra={"username": principal.username})
    await AdminAuthService(db).change_password(principal.username, payload.old_password, payload.new_password)
    await db.commit()
    return admin_response(request, {"username": principal.username}, "密码已更新")


def main() -> None:
    """演示认证路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
