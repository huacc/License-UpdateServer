"""管理员认证服务。

本服务落实 P4.1：
- 单管理员模型，无角色系统。
- 登录成功签发服务端会话，服务端仅存 session hash。
- 登录失败计数并按配置限流，同时写入失败审计。
- 登出和改密会撤销会话。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AdminAuthenticationError, ResourceNotFoundError
from app.infrastructure.database.models import Admin, AdminSession, AuditLog
from app.infrastructure.repositories.admin_repository import AdminRepository, AdminSessionRepository
from app.infrastructure.repositories.audit_repository import AuditRepository
from app.modules.security.admin_auth import (
    generate_admin_session_token,
    hash_admin_password,
    hash_admin_session_token,
    verify_admin_password,
)
from app.settings import Settings, settings


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AdminPrincipal:
    """当前管理员身份。"""

    username: str


@dataclass(frozen=True)
class AdminLoginResult:
    """管理员登录结果。"""

    username: str
    session_token: str
    expires_at: datetime


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一会话 TTL 与锁定时间计算")
    return datetime.now(UTC)


def normalize_datetime(value: datetime) -> datetime:
    """把数据库时间统一为 UTC aware datetime。"""

    logger.info("规范化数据库时间，意图=兼容 SQLite 返回 naive datetime 的情况")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class AdminAuthService:
    """管理员认证服务。"""

    def __init__(self, session: AsyncSession, settings_obj: Settings = settings) -> None:
        """初始化管理员认证服务。"""

        logger.info("初始化管理员认证服务，意图=绑定仓储与安全配置")
        self.session = session
        self.settings = settings_obj
        self.admin_repository = AdminRepository(session)
        self.session_repository = AdminSessionRepository(session)
        self.audit_repository = AuditRepository(session)

    async def login(self, username: str, password: str, *, request_id: str = "req_admin_login") -> AdminLoginResult:
        """校验口令并签发管理员会话。"""

        logger.info("执行管理员登录，意图=校验 argon2 口令并签发服务端会话", extra={"username": username})
        admin = await self.admin_repository.get_by_username(username)
        if admin is None:
            await self._record_auth_failure(username=username, request_id=request_id, failure_reason="OPS-0401")
            raise AdminAuthenticationError(message="管理员认证失败")

        self._assert_not_locked(admin)
        if not verify_admin_password(admin.password_hash, password):
            await self._handle_login_failure(admin=admin, request_id=request_id)
            raise AdminAuthenticationError(message="管理员认证失败")

        admin.failed_attempts = 0
        admin.locked_until = None
        admin.updated_at = utc_now()
        session_token = generate_admin_session_token()
        expires_at = utc_now() + timedelta(seconds=self.settings.admin_session_ttl_seconds)
        await self.session_repository.add(
            AdminSession(
                session_hash=hash_admin_session_token(session_token),
                username=admin.username,
                issued_at=utc_now(),
                expires_at=expires_at,
            )
        )
        await self.session.flush()
        logger.info("管理员登录成功，意图=返回会话明文一次并仅保存哈希", extra={"username": username})
        return AdminLoginResult(username=admin.username, session_token=session_token, expires_at=expires_at)

    async def validate_session(self, session_token: str) -> AdminPrincipal:
        """校验管理员会话并返回当前管理员。"""

        logger.info("校验管理员会话，意图=为管理面受保护端点解析 current_admin")
        session_hash = hash_admin_session_token(session_token)
        admin_session = await self.session_repository.get_by_session_hash(session_hash)
        if admin_session is None or admin_session.revoked_at is not None:
            raise AdminAuthenticationError(message="管理员会话无效")
        if normalize_datetime(admin_session.expires_at) <= utc_now():
            raise AdminAuthenticationError(message="管理员会话已过期")
        admin = await self.admin_repository.get_by_username(admin_session.username)
        if admin is None:
            raise AdminAuthenticationError(message="管理员账号不存在")
        return AdminPrincipal(username=admin.username)

    async def logout(self, session_token: str) -> None:
        """撤销当前管理员会话。"""

        logger.info("管理员登出，意图=撤销服务端会话")
        session_hash = hash_admin_session_token(session_token)
        await self.session_repository.revoke_session(session_hash, utc_now())

    async def change_password(self, username: str, old_password: str, new_password: str) -> None:
        """修改管理员口令并撤销旧会话。"""

        logger.info("修改管理员口令，意图=更新 argon2 哈希并使旧会话失效", extra={"username": username})
        admin = await self.admin_repository.get_by_username(username)
        if admin is None:
            raise ResourceNotFoundError(message="管理员不存在")
        if not verify_admin_password(admin.password_hash, old_password):
            raise AdminAuthenticationError(message="旧口令不正确")
        admin.password_hash = hash_admin_password(new_password)
        admin.failed_attempts = 0
        admin.locked_until = None
        admin.updated_at = utc_now()
        await self.session_repository.revoke_all_for_username(username, utc_now())
        await self.session.flush()

    def _assert_not_locked(self, admin: Admin) -> None:
        """检查管理员是否处于登录限流锁定期。"""

        logger.info("检查管理员锁定状态，意图=防止爆破口令", extra={"username": admin.username})
        if admin.locked_until is not None and normalize_datetime(admin.locked_until) > utc_now():
            raise AdminAuthenticationError(message="管理员登录已被临时锁定")

    async def _handle_login_failure(self, admin: Admin, request_id: str) -> None:
        """处理登录失败计数与锁定。"""

        logger.info("处理管理员登录失败，意图=累计失败次数并按配置触发限流", extra={"username": admin.username})
        admin.failed_attempts += 1
        if admin.failed_attempts >= self.settings.admin_login_max_failed_attempts:
            admin.locked_until = utc_now() + timedelta(seconds=self.settings.admin_login_lock_seconds)
        admin.updated_at = utc_now()
        await self._record_auth_failure(username=admin.username, request_id=request_id, failure_reason="OPS-0401")
        await self.session.flush()

    async def _record_auth_failure(self, username: str, request_id: str, failure_reason: str) -> None:
        """写入管理员认证失败审计。"""

        logger.info("写入管理员认证失败审计，意图=满足登录失败必须可追溯", extra={"username": username})
        await self.audit_repository.append(
            AuditLog(
                id=f"audit_{uuid4().hex}",
                request_id=request_id,
                operator=username or "unknown",
                action="api.auth_failed",
                result="failure",
                params_digest=f"username={username}",
                failure_reason=failure_reason,
            )
        )


def main() -> None:
    """演示管理员认证服务类型。"""

    logging.basicConfig(level=logging.INFO)
    print(AdminAuthService.__name__)


if __name__ == "__main__":
    main()
