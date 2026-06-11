"""在线租约服务。

本模块落实 P7.3：
- 首租约与续租都只写 `leases` 表。
- 续租绝不修改 `licenses.expires_at`。
- 续租接入 Bearer instance_token 鉴权、nonce 新鲜度、防重放、吊销感知和可选 token 轮换。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InstanceTokenInvalidError, ResourceNotFoundError
from app.infrastructure.database.models import InstanceToken, Lease
from app.infrastructure.repositories.instance_token_repository import InstanceTokenRepository
from app.infrastructure.repositories.lease_repository import LeaseRepository
from app.infrastructure.repositories.license_repository import LicenseRepository
from app.modules.security.api_auth import credential_hash, extract_bearer_token
from app.services.api_auth_service import ApiAuthService, InstanceCredential
from app.services.audit_service import AuditAction, AuditContext, AuditService
from app.services.instance_service import InstanceService


logger = logging.getLogger(__name__)
LeaseStatus = Literal["active", "revoked", "expired"]


@dataclass(frozen=True)
class RenewCommand:
    """在线续租命令。"""

    authorization: str | None
    instance_id: str
    license_id: str
    machine_fingerprint_hash: str
    nonce: str
    request_time: datetime | str
    current_lease_id: str | None = None
    app_version: str | None = None
    rotate_token: bool = False


@dataclass(frozen=True)
class LeaseResult:
    """在线续租结果。"""

    status: LeaseStatus
    server_time: datetime
    lease: Lease | None = None
    next_instance_token: str | None = None


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一租约服务时间")
    return datetime.now(UTC)


def normalize_datetime(value: datetime) -> datetime:
    """把时间统一为 UTC aware datetime。"""

    logger.info("规范化租约时间，意图=兼容 SQLite naive datetime")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _ensure_audit_context(context: AuditContext | None) -> AuditContext:
    """确保租约服务调用有审计上下文。"""

    logger.info("确保租约服务审计上下文，意图=保证续租链路可追溯")
    return context or AuditContext(request_id=f"req_{uuid4().hex}", operator="api")


class LeaseService:
    """在线租约应用服务。"""

    def __init__(self, session: AsyncSession) -> None:
        """初始化租约服务。"""

        logger.info("初始化租约服务，意图=绑定租约、License、鉴权和审计服务")
        self.session = session
        self.repository = LeaseRepository(session)
        self.license_repository = LicenseRepository(session)
        self.instance_token_repository = InstanceTokenRepository(session)
        self.api_auth_service = ApiAuthService(session)
        self.instance_service = InstanceService(session)
        self.audit_service = AuditService(session)

    async def open_first_lease(self, license_id: str, instance_id: str, server_time: datetime) -> Lease:
        """激活时创建首个租约。"""

        logger.info("创建首租约，意图=激活成功后返回 lease_version=1", extra={"license_id": license_id})
        license_row = await self.license_repository.get(license_id)
        if license_row is None:
            raise ResourceNotFoundError(message="License 不存在")
        normalized_server_time = normalize_datetime(server_time)
        interval_hours = license_row.lease_interval_hours or 168
        return await self.repository.create_lease(
            lease_id=f"lease_{uuid4().hex[:24]}",
            license_id=license_id,
            instance_id=instance_id,
            lease_version=1,
            issued_at=normalized_server_time,
            lease_expires_at=normalized_server_time + timedelta(hours=interval_hours),
            server_time=normalized_server_time,
        )

    async def get_current(self, license_id: str) -> Lease | None:
        """读取当前租约。"""

        logger.info("读取当前租约，意图=为续租和对客查询提供最大版本")
        return await self.repository.get_current(license_id)

    async def renew(self, command: RenewCommand, *, context: AuditContext | None = None) -> LeaseResult:
        """执行在线续租。"""

        logger.info("执行在线续租，意图=延长租约且不修改 License.expires_at", extra={"license_id": command.license_id})
        ctx = _ensure_audit_context(context)
        revoked_result = await self._revoked_result_for_revoked_token(command)
        if revoked_result is not None:
            await self.audit_service.record_failure(
                AuditAction.API_AUTH_FAILED,
                context=ctx,
                instance_id=command.instance_id,
                license_id=command.license_id,
                failure_reason=InstanceTokenInvalidError.default_definition.error_code,
            )
            return revoked_result

        credential = await self.api_auth_service.verify_instance_token_from_authorization(
            command.authorization,
            expected_instance_id=command.instance_id,
            expected_license_id=command.license_id,
            context=ctx,
        )
        await self.api_auth_service.assert_fresh(command.instance_id, command.nonce, command.request_time, context=ctx)

        license_row = await self.license_repository.get(command.license_id)
        if license_row is None:
            raise ResourceNotFoundError(message="License 不存在")
        current_time = utc_now()
        if license_row.state == "revoked":
            return await self._record_terminal_result("revoked", current_time, command, ctx)
        if normalize_datetime(license_row.expires_at) <= current_time:
            return await self._record_terminal_result("expired", current_time, command, ctx)

        await self.instance_service.assert_active(
            command.instance_id,
            context=ctx,
            guarded_action=AuditAction.LICENSE_LEASE_RENEW,
        )
        await self.instance_service.assert_fingerprint(
            command.instance_id,
            command.machine_fingerprint_hash,
            context=ctx,
            guarded_action=AuditAction.LICENSE_LEASE_RENEW,
        )

        current_lease = await self.repository.get_current(command.license_id)
        if command.current_lease_id is not None and current_lease is not None and current_lease.id != command.current_lease_id:
            await self.audit_service.record(
                AuditAction.LICENSE_LEASE_RENEW,
                context=ctx,
                instance_id=command.instance_id,
                license_id=command.license_id,
            )
            return LeaseResult(status="active", lease=current_lease, server_time=normalize_datetime(current_lease.server_time))
        previous_server_time = normalize_datetime(current_lease.server_time) if current_lease is not None else current_time
        server_time = max(current_time, previous_server_time)
        next_version = (current_lease.lease_version if current_lease is not None else 0) + 1
        interval_hours = license_row.lease_interval_hours or 168
        lease = await self.repository.create_next_or_current(
            lease_id=f"lease_{uuid4().hex[:24]}",
            license_id=command.license_id,
            instance_id=command.instance_id,
            lease_version=next_version,
            issued_at=server_time,
            lease_expires_at=server_time + timedelta(hours=interval_hours),
            server_time=server_time,
        )
        await self.instance_service.record_heartbeat(
            command.instance_id,
            current_version=command.app_version,
            heartbeat_at=server_time,
            context=ctx,
        )
        next_token = await self.api_auth_service.maybe_rotate_instance_token(
            should_rotate=command.rotate_token,
            current_token_hash=credential.token_hash,
            instance_id=command.instance_id,
            license_id=command.license_id,
            context=ctx,
        )
        await self.audit_service.record(
            AuditAction.LICENSE_LEASE_RENEW,
            context=ctx,
            instance_id=command.instance_id,
            license_id=command.license_id,
        )
        return LeaseResult(status="active", lease=lease, server_time=server_time, next_instance_token=next_token)

    async def _record_terminal_result(
        self,
        status: LeaseStatus,
        server_time: datetime,
        command: RenewCommand,
        context: AuditContext,
    ) -> LeaseResult:
        """记录 revoked/expired 续租终态并返回。"""

        logger.info("返回续租终态，意图=让 LCS 感知吊销或过期", extra={"status": status})
        await self.audit_service.record(
            AuditAction.LICENSE_LEASE_RENEW,
            context=context,
            instance_id=command.instance_id,
            license_id=command.license_id,
        )
        return LeaseResult(status=status, server_time=server_time)

    async def _revoked_result_for_revoked_token(self, command: RenewCommand) -> LeaseResult | None:
        """续租路径对已吊销 token 返回 revoked，而不是泄露其他失效原因。"""

        logger.info("检查吊销 token 的续租结果，意图=满足续租吊销感知语义")
        try:
            plaintext_token = extract_bearer_token(command.authorization)
        except InstanceTokenInvalidError:
            return None
        token_hash = credential_hash(plaintext_token)
        record: InstanceToken | None = await self.instance_token_repository.get_by_token_hash(token_hash)
        if record is None or record.status != "revoked":
            return None
        if record.instance_id != command.instance_id or record.license_id != command.license_id:
            return None
        license_row = await self.license_repository.get(command.license_id)
        if license_row is None or license_row.state != "revoked":
            return None
        return LeaseResult(status="revoked", server_time=utc_now())


def main() -> None:
    """演示租约服务类型。"""

    logging.basicConfig(level=logging.INFO)
    print(LeaseService.__name__)


if __name__ == "__main__":
    main()
