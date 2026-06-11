"""管理员与管理会话仓储。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select, update

from app.infrastructure.database.models import Admin, AdminSession
from app.infrastructure.repositories.base import BaseRepository


logger = logging.getLogger(__name__)


class AdminRepository(BaseRepository[Admin]):
    """管理员表基础仓储。"""

    model_type = Admin

    async def get_by_username(self, username: str) -> Admin | None:
        """按用户名读取管理员。"""

        logger.info("按用户名查询管理员，意图=为管理面登录与会话校验提供账号记录", extra={"username": username})
        return await self.get(username)


class AdminSessionRepository(BaseRepository[AdminSession]):
    """管理员会话表基础仓储。"""

    model_type = AdminSession

    async def get_by_session_hash(self, session_hash: str) -> AdminSession | None:
        """按会话哈希读取会话。"""

        logger.info("按会话哈希查询管理员会话，意图=校验浏览器会话是否有效")
        return await self.get(session_hash)

    async def revoke_session(self, session_hash: str, revoked_at: datetime | None = None) -> int:
        """撤销单个会话。"""

        logger.info("撤销管理员会话，意图=使登出后的会话立即失效")
        moment = revoked_at or datetime.now(UTC)
        statement = (
            update(AdminSession)
            .where(AdminSession.session_hash == session_hash, AdminSession.revoked_at.is_(None))
            .values(revoked_at=moment)
        )
        result = await self.session.execute(statement)
        await self.session.flush()
        return int(result.rowcount or 0)

    async def revoke_all_for_username(self, username: str, revoked_at: datetime | None = None) -> int:
        """撤销指定管理员的全部未撤销会话。"""

        logger.info("撤销管理员全部会话，意图=改密后让旧会话全部失效", extra={"username": username})
        moment = revoked_at or datetime.now(UTC)
        statement = (
            update(AdminSession)
            .where(AdminSession.username == username, AdminSession.revoked_at.is_(None))
            .values(revoked_at=moment)
        )
        result = await self.session.execute(statement)
        await self.session.flush()
        return int(result.rowcount or 0)

    async def list_active_for_username(self, username: str) -> list[AdminSession]:
        """列出指定管理员未撤销会话。"""

        logger.info("查询管理员未撤销会话，意图=为测试和安全状态检查提供会话列表", extra={"username": username})
        result = await self.session.scalars(
            select(AdminSession).where(AdminSession.username == username, AdminSession.revoked_at.is_(None))
        )
        return list(result.all())


def main() -> None:
    """演示管理员仓储绑定的 ORM 模型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行管理员仓储示例，意图=确认仓储模型绑定")
    print(AdminRepository.model_type.__tablename__)
    print(AdminSessionRepository.model_type.__tablename__)


if __name__ == "__main__":
    main()
