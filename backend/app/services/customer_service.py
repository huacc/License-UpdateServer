"""客户服务。

本模块落实 P5.2：
- 创建、编辑、停用客户并写审计。
- 停用客户不物理删除，不级联改实例表，激活/续租护栏由实例服务统一检查客户状态。
- 支持客户列表过滤，满足后续管理面客户台账 API 的服务层入口。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ContractPayloadInvalidError, DisabledResourceConflictError, InstanceDisabledOrLicenseRevokedError, ResourceNotFoundError
from app.domain.value_objects.business_scope import CustomerType, customer_type_values, owner_customer_type_values
from app.infrastructure.database.models import Customer
from app.infrastructure.repositories.customer_repository import CustomerRepository
from app.services.audit_service import AuditAction, AuditContext, AuditService


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CreateCustomerCommand:
    """创建客户命令。"""

    name: str
    customer_type: str = CustomerType.END_CUSTOMER.value
    parent_customer_id: str | None = None
    contact: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class UpdateCustomerCommand:
    """编辑客户命令。"""

    name: str | None = None
    customer_type: str | None = None
    parent_customer_id: str | None = None
    contact: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class CustomerQuery:
    """客户列表过滤条件。"""

    keyword: str | None = None
    status: str | None = None
    customer_type: str | None = None
    parent_customer_id: str | None = None
    limit: int = 100
    offset: int = 0


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一客户更新时间")
    return datetime.now(UTC)


def _ensure_audit_context(context: AuditContext | None) -> AuditContext:
    """确保客户服务调用有审计上下文。"""

    logger.info("确保客户服务审计上下文，意图=保证所有客户变更可追溯")
    return context or AuditContext(request_id=f"req_{uuid4().hex}", operator="admin")


def _normalize_parent_customer_id(parent_customer_id: str | None) -> str | None:
    """规范化上级客户 ID，空字符串视为未绑定。"""

    logger.info("规范化上级客户 ID，意图=兼容前端表单清空归属方")
    if parent_customer_id is None:
        return None
    stripped = parent_customer_id.strip()
    return stripped or None


class CustomerService:
    """客户应用服务。"""

    def __init__(self, session: AsyncSession) -> None:
        """初始化客户服务。"""

        logger.info("初始化客户服务，意图=绑定客户仓储与审计服务")
        self.session = session
        self.repository = CustomerRepository(session)
        self.audit_service = AuditService(session)

    async def _validate_customer_role(
        self,
        *,
        customer_type: str,
        parent_customer_id: str | None,
        current_customer_id: str | None = None,
    ) -> str | None:
        """校验客户角色与上级归属关系，并返回规范化后的上级 ID。"""

        logger.info(
            "校验客户角色与归属关系，意图=保证最终客户只绑定到渠道或销售",
            extra={"customer_type": customer_type, "parent_customer_id": parent_customer_id},
        )
        if customer_type not in customer_type_values():
            raise ContractPayloadInvalidError(message="客户角色必须是 end_customer、channel 或 sales")
        normalized_parent_id = _normalize_parent_customer_id(parent_customer_id)
        if customer_type in owner_customer_type_values():
            if normalized_parent_id is not None:
                raise ContractPayloadInvalidError(message="渠道和销售不能绑定上级客户")
            return None
        if normalized_parent_id is None:
            return None
        if normalized_parent_id == current_customer_id:
            raise ContractPayloadInvalidError(message="客户不能绑定自己作为上级")
        parent = await self.repository.get(normalized_parent_id)
        if parent is None:
            raise ResourceNotFoundError(message="渠道或销售不存在")
        if parent.customer_type not in owner_customer_type_values():
            raise ContractPayloadInvalidError(message="最终客户只能绑定到渠道或销售")
        if parent.status != "active":
            raise DisabledResourceConflictError(message="渠道或销售已停用，不能继续绑定最终客户")
        return normalized_parent_id

    async def create(self, command: CreateCustomerCommand, *, context: AuditContext | None = None) -> Customer:
        """创建客户并记录成功审计。"""

        logger.info("创建客户，意图=新增客户台账记录", extra={"customer_name": command.name})
        ctx = _ensure_audit_context(context)
        parent_customer_id = await self._validate_customer_role(
            customer_type=command.customer_type,
            parent_customer_id=command.parent_customer_id,
        )
        customer = Customer(
            id=f"cust_{uuid4().hex[:24]}",
            name=command.name,
            customer_type=command.customer_type,
            parent_customer_id=parent_customer_id,
            contact=command.contact,
            note=command.note,
            status="active",
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        created = await self.repository.add(customer)
        await self.audit_service.record(
            AuditAction.CUSTOMER_CREATE,
            context=ctx,
            customer_id=created.id,
        )
        return created

    async def update(
        self,
        customer_id: str,
        command: UpdateCustomerCommand,
        *,
        context: AuditContext | None = None,
    ) -> Customer:
        """编辑客户基础信息并记录审计。"""

        logger.info("编辑客户，意图=更新客户名称、联系人或备注", extra={"customer_id": customer_id})
        ctx = _ensure_audit_context(context)
        customer = await self.repository.get(customer_id)
        if customer is None:
            await self.audit_service.record_failure(
                AuditAction.CUSTOMER_UPDATE,
                context=ctx,
                customer_id=customer_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="客户不存在")

        next_customer_type = command.customer_type or customer.customer_type
        next_parent_customer_id = command.parent_customer_id if command.parent_customer_id is not None else customer.parent_customer_id
        if next_customer_type in owner_customer_type_values():
            logger.info("清空渠道或销售上级归属，意图=保证渠道与销售处于同级客户角色")
            next_parent_customer_id = None
        normalized_parent_id = await self._validate_customer_role(
            customer_type=next_customer_type,
            parent_customer_id=next_parent_customer_id,
            current_customer_id=customer.id,
        )

        values: dict[str, object] = {"updated_at": utc_now(), "customer_type": next_customer_type, "parent_customer_id": normalized_parent_id}
        if command.name is not None:
            values["name"] = command.name
        if command.contact is not None:
            values["contact"] = command.contact
        if command.note is not None:
            values["note"] = command.note
        updated = await self.repository.update(customer, **values)
        await self.audit_service.record(
            AuditAction.CUSTOMER_UPDATE,
            context=ctx,
            customer_id=updated.id,
        )
        return updated

    async def disable(self, customer_id: str, *, context: AuditContext | None = None) -> Customer:
        """停用客户并记录审计。"""

        logger.info("停用客户，意图=阻断其下实例继续在线激活或续租", extra={"customer_id": customer_id})
        ctx = _ensure_audit_context(context)
        customer = await self.repository.get(customer_id)
        if customer is None:
            await self.audit_service.record_failure(
                AuditAction.CUSTOMER_DISABLE,
                context=ctx,
                customer_id=customer_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="客户不存在")
        if customer.status == "disabled":
            await self.audit_service.record_failure(
                AuditAction.CUSTOMER_DISABLE,
                context=ctx,
                customer_id=customer_id,
                failure_reason=DisabledResourceConflictError.default_definition.error_code,
            )
            raise DisabledResourceConflictError(message="客户已停用")

        disabled = await self.repository.update(customer, status="disabled", updated_at=utc_now())
        await self.audit_service.record(
            AuditAction.CUSTOMER_DISABLE,
            context=ctx,
            customer_id=disabled.id,
        )
        return disabled

    async def enable(self, customer_id: str, *, context: AuditContext | None = None) -> Customer:
        """启用客户并记录审计。"""

        logger.info("启用客户，意图=恢复其下实例在线激活或续租资格", extra={"customer_id": customer_id})
        ctx = _ensure_audit_context(context)
        customer = await self.repository.get(customer_id)
        if customer is None:
            await self.audit_service.record_failure(
                "customer.enable",
                context=ctx,
                customer_id=customer_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="客户不存在")
        enabled = await self.repository.update(customer, status="active", updated_at=utc_now())
        await self.audit_service.record("customer.enable", context=ctx, customer_id=enabled.id)
        return enabled

    async def get(self, customer_id: str) -> Customer:
        """读取客户详情。"""

        logger.info("读取客户详情，意图=供服务层和管理面复用", extra={"customer_id": customer_id})
        customer = await self.repository.get(customer_id)
        if customer is None:
            raise ResourceNotFoundError(message="客户不存在")
        return customer

    async def list(self, query: CustomerQuery | None = None) -> Sequence[Customer]:
        """读取客户列表。"""

        logger.info("读取客户列表，意图=支持客户台账分页筛选")
        actual_query = query or CustomerQuery()
        return await self.repository.search(
            keyword=actual_query.keyword,
            status=actual_query.status,
            customer_type=actual_query.customer_type,
            parent_customer_id=actual_query.parent_customer_id,
            limit=actual_query.limit,
            offset=actual_query.offset,
        )

    async def assert_active(
        self,
        customer_id: str,
        *,
        context: AuditContext | None = None,
        guarded_action: AuditAction | str = AuditAction.LICENSE_ACTIVATE,
    ) -> Customer:
        """校验客户可用于在线激活或续租。"""

        logger.info("校验客户停用护栏，意图=阻止停用客户继续激活或续租", extra={"customer_id": customer_id})
        ctx = _ensure_audit_context(context)
        customer = await self.repository.get(customer_id)
        if customer is None:
            await self.audit_service.record_failure(
                guarded_action,
                context=ctx,
                customer_id=customer_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="客户不存在")
        if customer.status != "active":
            await self.audit_service.record_failure(
                guarded_action,
                context=ctx,
                customer_id=customer_id,
                failure_reason=InstanceDisabledOrLicenseRevokedError.default_definition.error_code,
            )
            raise InstanceDisabledOrLicenseRevokedError(message="客户已停用，拒绝在线激活或续租")
        return customer


def main() -> None:
    """演示客户服务命令类型。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行客户服务示例，意图=展示创建客户命令")
    print(CreateCustomerCommand(name="示例客户"))


if __name__ == "__main__":
    main()
