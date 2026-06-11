"""实例服务。

本模块落实 P5.3：
- 创建、编辑、停用实例并写审计。
- 绑定机器指纹摘要，只接受 SHA-256 64 位小写十六进制摘要。
- 提供心跳与当前版本回写入口，供后续 LeaseService.renew 调用。
- `assert_active` 统一检查实例与所属客户状态，作为激活/续租前置护栏。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ContractPayloadInvalidError,
    DisabledResourceConflictError,
    InstanceDisabledOrLicenseRevokedError,
    MachineFingerprintMismatchError,
    ResourceNotFoundError,
)
from app.domain.value_objects.business_scope import DEFAULT_PRODUCT_ID, CustomerType
from app.infrastructure.database.models import Instance
from app.infrastructure.repositories.customer_repository import CustomerRepository
from app.infrastructure.repositories.instance_repository import InstanceRepository
from app.services.audit_service import AuditAction, AuditContext, AuditService
from app.services.business_scope_service import BusinessScopeService


logger = logging.getLogger(__name__)
SHA256_HEX_PATTERN = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_ENVIRONMENTS = {"prod", "staging", "internal", "dr", None}


@dataclass(frozen=True)
class CreateInstanceCommand:
    """创建部署实例命令。"""

    customer_id: str
    name: str
    product_id: str | None = DEFAULT_PRODUCT_ID
    environment: str | None = None
    contact: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class UpdateInstanceCommand:
    """编辑部署实例命令。"""

    name: str | None = None
    product_id: str | None = None
    environment: str | None = None
    contact: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class InstanceQuery:
    """实例列表过滤条件。"""

    customer_id: str | None = None
    product_id: str | None = None
    environment: str | None = None
    status: str | None = None
    limit: int = 100
    offset: int = 0


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一实例状态更新时间")
    return datetime.now(UTC)


def normalize_datetime(value: datetime) -> datetime:
    """把数据库或调用方时间统一为 UTC aware datetime。"""

    logger.info("规范化实例时间，意图=兼容 SQLite naive datetime")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _ensure_audit_context(context: AuditContext | None) -> AuditContext:
    """确保实例服务调用有审计上下文。"""

    logger.info("确保实例服务审计上下文，意图=保证所有实例变更可追溯")
    return context or AuditContext(request_id=f"req_{uuid4().hex}", operator="admin")


def _validate_environment(environment: str | None) -> None:
    """校验部署环境取值。"""

    logger.info("校验部署环境，意图=限制为产品定义的 prod/staging/internal/dr")
    if environment not in ALLOWED_ENVIRONMENTS:
        raise ContractPayloadInvalidError(message="部署环境必须是 prod、staging、internal、dr 或空值")


def _validate_fingerprint_hash(fingerprint_hash: str) -> None:
    """校验机器指纹摘要格式。"""

    logger.info("校验机器指纹摘要，意图=只保存 SHA-256 摘要不保存硬件明文")
    if not SHA256_HEX_PATTERN.fullmatch(fingerprint_hash):
        raise ContractPayloadInvalidError(message="机器指纹摘要必须是 64 位小写十六进制 SHA-256")


class InstanceService:
    """部署实例应用服务。"""

    def __init__(self, session: AsyncSession) -> None:
        """初始化实例服务。"""

        logger.info("初始化实例服务，意图=绑定实例、客户仓储与审计服务")
        self.repository = InstanceRepository(session)
        self.customer_repository = CustomerRepository(session)
        self.audit_service = AuditService(session)
        self.scope_service = BusinessScopeService(session)

    async def create(self, command: CreateInstanceCommand, *, context: AuditContext | None = None) -> Instance:
        """创建部署实例并绑定客户。"""

        logger.info("创建实例，意图=新增客户部署实例台账", extra={"customer_id": command.customer_id})
        ctx = _ensure_audit_context(context)
        _validate_environment(command.environment)
        customer = await self.customer_repository.get(command.customer_id)
        if customer is None:
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_CREATE,
                context=ctx,
                customer_id=command.customer_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="客户不存在")
        if customer.status != "active":
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_CREATE,
                context=ctx,
                customer_id=command.customer_id,
                failure_reason=DisabledResourceConflictError.default_definition.error_code,
            )
            raise DisabledResourceConflictError(message="客户已停用，不能创建新实例")
        if customer.customer_type != CustomerType.END_CUSTOMER.value:
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_CREATE,
                context=ctx,
                customer_id=command.customer_id,
                failure_reason=ContractPayloadInvalidError.default_definition.error_code,
            )
            raise ContractPayloadInvalidError(message="只有最终客户可以创建部署实例")
        scope = await self.scope_service.ensure_customer_product_binding(command.product_id, customer.id)

        instance = Instance(
            id=f"inst_{uuid4().hex[:24]}",
            customer_id=command.customer_id,
            product_id=scope.product.id,
            name=command.name,
            environment=command.environment,
            contact=command.contact,
            note=command.note,
            status="active",
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        created = await self.repository.add(instance)
        await self.audit_service.record(
            AuditAction.INSTANCE_CREATE,
            context=ctx,
            customer_id=created.customer_id,
            instance_id=created.id,
        )
        return created

    async def update(
        self,
        instance_id: str,
        command: UpdateInstanceCommand,
        *,
        context: AuditContext | None = None,
    ) -> Instance:
        """编辑实例基础信息并记录审计。"""

        logger.info("编辑实例，意图=更新实例名称、环境、联系人或备注", extra={"instance_id": instance_id})
        ctx = _ensure_audit_context(context)
        if command.environment is not None:
            _validate_environment(command.environment)
        instance = await self.repository.get(instance_id)
        if instance is None:
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_UPDATE,
                context=ctx,
                instance_id=instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="实例不存在")

        values: dict[str, object] = {"updated_at": utc_now()}
        if command.product_id is not None:
            scope = await self.scope_service.ensure_customer_product_binding(command.product_id, instance.customer_id)
            values["product_id"] = scope.product.id
        if command.name is not None:
            values["name"] = command.name
        if command.environment is not None:
            values["environment"] = command.environment
        if command.contact is not None:
            values["contact"] = command.contact
        if command.note is not None:
            values["note"] = command.note
        updated = await self.repository.update(instance, **values)
        await self.audit_service.record(
            AuditAction.INSTANCE_UPDATE,
            context=ctx,
            customer_id=updated.customer_id,
            instance_id=updated.id,
        )
        return updated

    async def bind_fingerprint(
        self,
        instance_id: str,
        fingerprint_hash: str,
        *,
        context: AuditContext | None = None,
    ) -> Instance:
        """绑定机器指纹摘要。"""

        logger.info("绑定机器指纹摘要，意图=把实例与客户侧机器码摘要关联", extra={"instance_id": instance_id})
        ctx = _ensure_audit_context(context)
        try:
            _validate_fingerprint_hash(fingerprint_hash)
        except ContractPayloadInvalidError:
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_BIND_FINGERPRINT,
                context=ctx,
                instance_id=instance_id,
                failure_reason=ContractPayloadInvalidError.default_definition.error_code,
            )
            raise
        instance = await self.repository.get(instance_id)
        if instance is None:
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_BIND_FINGERPRINT,
                context=ctx,
                instance_id=instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="实例不存在")

        updated = await self.repository.update(
            instance,
            machine_fingerprint_hash=fingerprint_hash,
            updated_at=utc_now(),
        )
        await self.audit_service.record(
            AuditAction.INSTANCE_BIND_FINGERPRINT,
            context=ctx,
            customer_id=updated.customer_id,
            instance_id=updated.id,
        )
        return updated

    async def record_heartbeat(
        self,
        instance_id: str,
        *,
        current_version: str | None,
        heartbeat_at: datetime | None = None,
        context: AuditContext | None = None,
    ) -> Instance:
        """回写最近心跳和当前版本。"""

        logger.info("回写实例心跳，意图=保存续租流程上报的最近心跳与当前版本", extra={"instance_id": instance_id})
        ctx = _ensure_audit_context(context)
        instance = await self.repository.get(instance_id)
        if instance is None:
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_HEARTBEAT,
                context=ctx,
                instance_id=instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="实例不存在")

        now = normalize_datetime(heartbeat_at or utc_now())
        updated = await self.repository.update(
            instance,
            current_version=current_version,
            last_heartbeat_at=now,
            updated_at=now,
        )
        await self.audit_service.record(
            AuditAction.INSTANCE_HEARTBEAT,
            context=ctx,
            customer_id=updated.customer_id,
            instance_id=updated.id,
        )
        return updated

    async def disable(self, instance_id: str, *, context: AuditContext | None = None) -> Instance:
        """停用实例并记录审计。"""

        logger.info("停用实例，意图=阻断该实例继续在线激活或续租", extra={"instance_id": instance_id})
        ctx = _ensure_audit_context(context)
        instance = await self.repository.get(instance_id)
        if instance is None:
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_DISABLE,
                context=ctx,
                instance_id=instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="实例不存在")
        if instance.status == "disabled":
            await self.audit_service.record_failure(
                AuditAction.INSTANCE_DISABLE,
                context=ctx,
                customer_id=instance.customer_id,
                instance_id=instance_id,
                failure_reason=DisabledResourceConflictError.default_definition.error_code,
            )
            raise DisabledResourceConflictError(message="实例已停用")

        disabled = await self.repository.update(instance, status="disabled", updated_at=utc_now())
        await self.audit_service.record(
            AuditAction.INSTANCE_DISABLE,
            context=ctx,
            customer_id=disabled.customer_id,
            instance_id=disabled.id,
        )
        return disabled

    async def enable(self, instance_id: str, *, context: AuditContext | None = None) -> Instance:
        """启用实例并记录审计。"""

        logger.info("启用实例，意图=恢复该实例在线激活或续租资格", extra={"instance_id": instance_id})
        ctx = _ensure_audit_context(context)
        instance = await self.repository.get(instance_id)
        if instance is None:
            await self.audit_service.record_failure(
                "instance.enable",
                context=ctx,
                instance_id=instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="实例不存在")
        enabled = await self.repository.update(instance, status="active", updated_at=utc_now())
        await self.audit_service.record(
            "instance.enable",
            context=ctx,
            customer_id=enabled.customer_id,
            instance_id=enabled.id,
        )
        return enabled

    async def get(self, instance_id: str) -> Instance:
        """读取实例详情。"""

        logger.info("读取实例详情，意图=供服务层和管理面复用", extra={"instance_id": instance_id})
        instance = await self.repository.get(instance_id)
        if instance is None:
            raise ResourceNotFoundError(message="实例不存在")
        return instance

    async def assert_fingerprint(
        self,
        instance_id: str,
        fingerprint_hash: str,
        *,
        context: AuditContext | None = None,
        guarded_action: AuditAction | str = AuditAction.LICENSE_ISSUE,
        bind_if_missing: bool = False,
    ) -> Instance:
        """校验实例绑定的机器指纹摘要。"""

        logger.info("校验实例机器指纹，意图=阻止机器码与实例绑定关系不一致", extra={"instance_id": instance_id})
        ctx = _ensure_audit_context(context)
        try:
            _validate_fingerprint_hash(fingerprint_hash)
        except ContractPayloadInvalidError:
            await self.audit_service.record_failure(
                guarded_action,
                context=ctx,
                instance_id=instance_id,
                failure_reason=ContractPayloadInvalidError.default_definition.error_code,
            )
            raise

        instance = await self.repository.get(instance_id)
        if instance is None:
            await self.audit_service.record_failure(
                guarded_action,
                context=ctx,
                instance_id=instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="实例不存在")

        if instance.machine_fingerprint_hash is None and bind_if_missing:
            return await self.repository.update(instance, machine_fingerprint_hash=fingerprint_hash, updated_at=utc_now())
        if instance.machine_fingerprint_hash != fingerprint_hash:
            await self.audit_service.record_failure(
                guarded_action,
                context=ctx,
                customer_id=instance.customer_id,
                instance_id=instance.id,
                failure_reason=MachineFingerprintMismatchError.default_definition.error_code,
            )
            raise MachineFingerprintMismatchError(message="机器指纹与实例绑定不匹配")
        return instance

    async def list(self, query: InstanceQuery | None = None) -> Sequence[Instance]:
        """读取实例列表。"""

        logger.info("读取实例列表，意图=支持实例台账分页筛选")
        actual_query = query or InstanceQuery()
        return await self.repository.search(
            customer_id=actual_query.customer_id,
            product_id=actual_query.product_id,
            environment=actual_query.environment,
            status=actual_query.status,
            limit=actual_query.limit,
            offset=actual_query.offset,
        )

    async def assert_active(
        self,
        instance_id: str,
        *,
        context: AuditContext | None = None,
        guarded_action: AuditAction | str = AuditAction.LICENSE_ACTIVATE,
    ) -> Instance:
        """校验实例和所属客户可用于在线激活或续租。"""

        logger.info("校验实例停用护栏，意图=集中阻断停用实例或停用客户的在线操作", extra={"instance_id": instance_id})
        ctx = _ensure_audit_context(context)
        instance = await self.repository.get(instance_id)
        if instance is None:
            await self.audit_service.record_failure(
                guarded_action,
                context=ctx,
                instance_id=instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="实例不存在")
        customer = await self.customer_repository.get(instance.customer_id)
        if customer is None:
            await self.audit_service.record_failure(
                guarded_action,
                context=ctx,
                customer_id=instance.customer_id,
                instance_id=instance.id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="客户不存在")
        if instance.status != "active" or customer.status != "active":
            await self.audit_service.record_failure(
                guarded_action,
                context=ctx,
                customer_id=instance.customer_id,
                instance_id=instance.id,
                failure_reason=InstanceDisabledOrLicenseRevokedError.default_definition.error_code,
            )
            raise InstanceDisabledOrLicenseRevokedError(message="实例或客户已停用，拒绝在线激活或续租")
        return instance


def main() -> None:
    """演示实例服务命令类型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行实例服务示例，意图=展示创建实例命令")
    print(CreateInstanceCommand(customer_id="cust_demo", name="生产实例", environment="prod"))


if __name__ == "__main__":
    main()
