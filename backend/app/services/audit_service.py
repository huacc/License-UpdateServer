"""审计服务。

本模块落实 P5.1：
- 只通过 `AuditRepository.append` 追加审计记录。
- 支持按客户、实例、动作、结果和时间范围检索。
- 审计动作枚举覆盖客户、实例、License、版本、下载授权与认证失败关键动作。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import AuditLog
from app.infrastructure.repositories.audit_repository import AuditRepository


logger = logging.getLogger(__name__)
SECURITY_AUDIT_FAILURE_SESSION_FLAG = "security_audit_failure"


class AuditResult(StrEnum):
    """审计结果枚举。"""

    SUCCESS = "success"
    FAILURE = "failure"


class AuditAction(StrEnum):
    """审计动作枚举。

    枚举值与后端详设 §6.3.8 的 `audit_logs.action` 注释保持一致，并补齐 P5
    要求的 token 轮换、重置、签发、吊销、发布和下载授权动作。
    """

    CUSTOMER_CREATE = "customer.create"
    CUSTOMER_UPDATE = "customer.update"
    CUSTOMER_DISABLE = "customer.disable"
    INSTANCE_CREATE = "instance.create"
    INSTANCE_UPDATE = "instance.update"
    INSTANCE_DISABLE = "instance.disable"
    INSTANCE_BIND_FINGERPRINT = "instance.bind_fingerprint"
    INSTANCE_HEARTBEAT = "instance.heartbeat"
    LICENSE_ACTIVATE = "license.activate"
    LICENSE_LEASE_RENEW = "license.lease_renew"
    LICENSE_ISSUE = "license.issue"
    LICENSE_OFFLINE_ISSUE = "license.offline_issue"
    LICENSE_REVOKE = "license.revoke"
    LICENSE_TOKEN_ROTATE = "license.token_rotate"
    LICENSE_TOKEN_RESET = "license.token_reset"
    VERSION_PUBLISH = "version.publish"
    VERSION_UNPUBLISH = "version.unpublish"
    UPDATE_DOWNLOAD_GRANT = "update.download_grant"
    UPDATE_DOWNLOAD = "update.download"
    API_AUTH_FAILED = "api.auth_failed"


@dataclass(frozen=True)
class AuditContext:
    """审计上下文。

    `request_id` 用于串联一次请求链路，`operator` 记录操作者来源，`params_digest`
    只允许保存参数摘要或脱敏摘要，不保存授权码、token、私钥等明文。
    """

    request_id: str
    operator: str = "admin"
    ip: str | None = None
    params_digest: str | None = None
    duration_ms: int | None = None


@dataclass(frozen=True)
class AuditQuery:
    """审计检索条件。"""

    customer_id: str | None = None
    instance_id: str | None = None
    license_id: str | None = None
    version_id: str | None = None
    action: AuditAction | str | None = None
    result: AuditResult | str | None = None
    occurred_from: datetime | None = None
    occurred_to: datetime | None = None
    limit: int = 100
    offset: int = 0


@dataclass(frozen=True)
class AuditRecordCommand:
    """审计写入命令。"""

    action: AuditAction | str
    context: AuditContext
    result: AuditResult | str = AuditResult.SUCCESS
    customer_id: str | None = None
    instance_id: str | None = None
    license_id: str | None = None
    version_id: str | None = None
    failure_reason: str | None = None


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一审计发生时间")
    return datetime.now(UTC)


def action_value(action: AuditAction | str | None) -> str | None:
    """把审计动作枚举或字符串规范化为入库值。"""

    logger.info("规范化审计动作，意图=保证枚举与字符串调用都能落库")
    if action is None:
        return None
    if isinstance(action, AuditAction):
        return action.value
    return action


def result_value(result: AuditResult | str | None) -> str | None:
    """把审计结果枚举或字符串规范化为入库值。"""

    logger.info("规范化审计结果，意图=保证 success/failure 入库一致")
    if result is None:
        return None
    if isinstance(result, AuditResult):
        return result.value
    return result


def default_audit_context(*, operator: str = "system") -> AuditContext:
    """生成默认审计上下文。"""

    logger.info("生成默认审计上下文，意图=让服务层在未传请求上下文时仍可追溯")
    return AuditContext(request_id=f"req_{uuid4().hex}", operator=operator)


class AuditService:
    """append-only 审计服务。"""

    def __init__(self, session: AsyncSession) -> None:
        """初始化审计服务。"""

        logger.info("初始化审计服务，意图=绑定 append-only 审计仓储")
        self.repository = AuditRepository(session)

    async def record(
        self,
        action: AuditAction | str,
        *,
        context: AuditContext | None = None,
        result: AuditResult | str = AuditResult.SUCCESS,
        customer_id: str | None = None,
        instance_id: str | None = None,
        license_id: str | None = None,
        version_id: str | None = None,
        failure_reason: str | None = None,
    ) -> AuditLog:
        """追加一条审计记录。"""

        logger.info(
            "写入审计记录，意图=把关键业务动作追加到不可变审计表",
            extra={"action": action_value(action), "result": result_value(result)},
        )
        ctx = context or default_audit_context()
        record = AuditLog(
            id=f"audit_{uuid4().hex}",
            request_id=ctx.request_id,
            occurred_at=utc_now(),
            operator=ctx.operator,
            action=action_value(action) or "",
            customer_id=customer_id,
            instance_id=instance_id,
            license_id=license_id,
            version_id=version_id,
            result=result_value(result) or AuditResult.SUCCESS.value,
            ip=ctx.ip,
            params_digest=ctx.params_digest,
            failure_reason=failure_reason,
            duration_ms=ctx.duration_ms,
        )
        return await self.repository.append(record)

    async def record_command(self, command: AuditRecordCommand) -> AuditLog:
        """按命令对象追加审计记录。"""

        logger.info("按命令对象写审计，意图=为后续 API 层编排保留稳定入口")
        return await self.record(
            command.action,
            context=command.context,
            result=command.result,
            customer_id=command.customer_id,
            instance_id=command.instance_id,
            license_id=command.license_id,
            version_id=command.version_id,
            failure_reason=command.failure_reason,
        )

    async def record_failure(
        self,
        action: AuditAction | str,
        *,
        context: AuditContext | None = None,
        customer_id: str | None = None,
        instance_id: str | None = None,
        license_id: str | None = None,
        version_id: str | None = None,
        failure_reason: str,
    ) -> AuditLog:
        """追加失败审计记录。"""

        logger.info(
            "写入失败审计，意图=确保失败原因也能被追溯",
            extra={"action": action_value(action), "failure_reason": failure_reason},
        )
        return await self.record(
            action,
            context=context,
            result=AuditResult.FAILURE,
            customer_id=customer_id,
            instance_id=instance_id,
            license_id=license_id,
            version_id=version_id,
            failure_reason=failure_reason,
        )

    async def record_security_failure(
        self,
        action: AuditAction | str,
        *,
        context: AuditContext | None = None,
        customer_id: str | None = None,
        instance_id: str | None = None,
        license_id: str | None = None,
        version_id: str | None = None,
        failure_reason: str,
    ) -> AuditLog:
        """追加安全失败审计并标记异常请求需要提交。

        核心逻辑：部分失败路径会在写审计后立即抛出异常。请求级数据库依赖会
        识别该标记，在异常路径提交安全审计，避免审计随错误响应回滚。
        """

        logger.info(
            "写入安全失败审计并标记提交，意图=确保认证与防重放失败可追溯",
            extra={"action": action_value(action), "failure_reason": failure_reason},
        )
        record = await self.record_failure(
            action,
            context=context,
            customer_id=customer_id,
            instance_id=instance_id,
            license_id=license_id,
            version_id=version_id,
            failure_reason=failure_reason,
        )
        self.repository.session.info[SECURITY_AUDIT_FAILURE_SESSION_FLAG] = True
        return record

    async def search(self, query: AuditQuery) -> Sequence[AuditLog]:
        """按过滤条件检索审计记录。"""

        logger.info(
            "查询审计记录，意图=为管理面审计列表提供组合过滤",
            extra={"customer_id": query.customer_id, "instance_id": query.instance_id},
        )
        return await self.repository.search(
            customer_id=query.customer_id,
            instance_id=query.instance_id,
            action=action_value(query.action),
            result=result_value(query.result),
            license_id=query.license_id,
            version_id=query.version_id,
            occurred_from=query.occurred_from,
            occurred_to=query.occurred_to,
            limit=query.limit,
            offset=query.offset,
        )

    @staticmethod
    def action_values() -> set[str]:
        """返回已登记的审计动作集合。"""

        logger.info("读取审计动作集合，意图=供测试验证枚举齐备")
        return {action.value for action in AuditAction}


def main() -> None:
    """演示审计动作枚举。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行审计服务示例，意图=打印已登记审计动作")
    print(sorted(AuditService.action_values()))


if __name__ == "__main__":
    main()
