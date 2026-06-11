"""P5 客户、实例与审计服务阶段验收测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.core.exceptions import (
    ContractPayloadInvalidError,
    DisabledResourceConflictError,
    InstanceDisabledOrLicenseRevokedError,
    ResourceNotFoundError,
)
from app.domain.value_objects.business_scope import CustomerType
from app.infrastructure.database.session import AsyncSessionLocal
from app.infrastructure.repositories.audit_repository import AuditRepository
from app.infrastructure.repositories.instance_repository import InstanceRepository
from app.services.audit_service import (
    AuditAction,
    AuditContext,
    AuditQuery,
    AuditRecordCommand,
    AuditResult,
    AuditService,
)
from app.services.customer_service import CreateCustomerCommand, CustomerQuery, CustomerService, UpdateCustomerCommand
from app.services.instance_service import CreateInstanceCommand, InstanceQuery, InstanceService, UpdateInstanceCommand
from app.services.product_service import CreateProductCommand, ProductService


def unique_suffix() -> str:
    """生成测试用唯一后缀。"""

    return uuid4().hex[:12]


def request_context(name: str) -> AuditContext:
    """生成带唯一 request_id 的审计上下文。"""

    return AuditContext(
        request_id=f"req_p5_{name}_{unique_suffix()}",
        operator="pytest-admin",
        ip="127.0.0.1",
        params_digest=f"case={name}",
    )


def fingerprint(seed: str = "1") -> str:
    """返回符合契约的 64 位小写十六进制指纹摘要。"""

    return (seed * 64)[:64]


@pytest.mark.asyncio
async def test_audit_service_append_only_search_and_action_enum() -> None:
    """验证 AuditService append-only、过滤检索和动作枚举齐备。"""

    suffix = unique_suffix()
    customer_id = f"cust_audit_{suffix}"
    instance_id = f"inst_audit_{suffix}"
    before = datetime.now(UTC) - timedelta(seconds=5)
    async with AsyncSessionLocal() as session:
        try:
            service = AuditService(session)
            success = await service.record(
                AuditAction.LICENSE_ISSUE,
                context=request_context("audit_success"),
                customer_id=customer_id,
                instance_id=instance_id,
            )
            failure = await service.record_failure(
                AuditAction.UPDATE_DOWNLOAD_GRANT,
                context=request_context("audit_failure"),
                customer_id=customer_id,
                instance_id=instance_id,
                failure_reason="UPG-2003",
            )
            command_record = await service.record_command(
                AuditRecordCommand(
                    action=AuditAction.VERSION_PUBLISH,
                    context=request_context("audit_command"),
                    result=AuditResult.SUCCESS,
                    version_id=f"ver_{suffix}",
                )
            )

            by_customer = await service.search(AuditQuery(customer_id=customer_id, occurred_from=before))
            by_instance = await service.search(AuditQuery(instance_id=instance_id))
            by_action = await service.search(AuditQuery(action=AuditAction.LICENSE_ISSUE))
            by_result = await service.search(AuditQuery(result=AuditResult.FAILURE))
            repository = AuditRepository(session)

            success_id = success.id
            failure_id = failure.id
            command_id = command_record.id
            customer_result_ids = {row.id for row in by_customer}
            instance_result_ids = {row.id for row in by_instance}
            action_result_ids = {row.id for row in by_action}
            failure_reasons = {(row.id, row.failure_reason) for row in by_result}
            await session.rollback()

            assert success_id.startswith("audit_")
            assert failure_id.startswith("audit_")
            assert command_id.startswith("audit_")
            assert customer_result_ids >= {success_id, failure_id}
            assert instance_result_ids >= {success_id, failure_id}
            assert success_id in action_result_ids
            assert (failure_id, "UPG-2003") in failure_reasons
            assert not hasattr(repository, "update")
            assert not hasattr(repository, "delete")
        finally:
            await session.rollback()

    required_actions = {
        "license.token_rotate",
        "license.token_reset",
        "license.issue",
        "license.revoke",
        "version.publish",
        "update.download_grant",
    }
    assert required_actions <= AuditService.action_values()


@pytest.mark.asyncio
async def test_customer_service_crud_disable_guard_and_multiple_instances() -> None:
    """验证客户 CRUD、停用审计、停用护栏和一个客户绑定多实例。"""

    suffix = unique_suffix()
    async with AsyncSessionLocal() as session:
        try:
            customer_service = CustomerService(session)
            instance_service = InstanceService(session)
            instance_repository = InstanceRepository(session)

            customer = await customer_service.create(
                CreateCustomerCommand(name=f"P5客户{suffix}", contact="ops@example.com", note="初始备注"),
                context=request_context("customer_create"),
            )
            updated = await customer_service.update(
                customer.id,
                UpdateCustomerCommand(name=f"P5客户已编辑{suffix}", contact="support@example.com", note="已编辑"),
                context=request_context("customer_update"),
            )
            first_instance = await instance_service.create(
                CreateInstanceCommand(customer_id=customer.id, name=f"生产实例{suffix}", environment="prod"),
                context=request_context("instance_create_1"),
            )
            second_instance = await instance_service.create(
                CreateInstanceCommand(customer_id=customer.id, name=f"灾备实例{suffix}", environment="dr"),
                context=request_context("instance_create_2"),
            )
            listed_customers = await customer_service.list(CustomerQuery(keyword="P5客户已编辑", status="active"))
            customer_detail = await customer_service.get(customer.id)
            customer_instances = await instance_repository.list_by_customer(customer.id)

            disabled = await customer_service.disable(customer.id, context=request_context("customer_disable"))
            with pytest.raises(InstanceDisabledOrLicenseRevokedError) as guard_error:
                await instance_service.assert_active(
                    first_instance.id,
                    context=request_context("customer_disabled_guard"),
                    guarded_action=AuditAction.LICENSE_LEASE_RENEW,
                )
            with pytest.raises(DisabledResourceConflictError):
                await customer_service.disable(customer.id, context=request_context("customer_disable_again"))
            audit_rows = await AuditService(session).search(AuditQuery(customer_id=customer.id))

            updated_name = updated.name
            customer_detail_id = customer_detail.id
            listed_customer_ids = {row.id for row in listed_customers}
            customer_instance_ids = {row.id for row in customer_instances}
            disabled_status = disabled.status
            audit_actions = {row.action for row in audit_rows}
            guard_failures = {(row.action, row.result) for row in audit_rows}
            await session.rollback()

            assert updated_name == f"P5客户已编辑{suffix}"
            assert customer_detail_id == customer.id
            assert customer.id in listed_customer_ids
            assert customer_instance_ids >= {first_instance.id, second_instance.id}
            assert disabled_status == "disabled"
            assert guard_error.value.error_code == "LIC-1003"
            assert {"customer.create", "customer.update", "customer.disable"} <= audit_actions
            assert ("license.lease_renew", "failure") in guard_failures
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_customer_role_product_scope_and_instance_product_binding() -> None:
    """验证最终客户、渠道/销售和产品绑定形成可追溯业务归属链。"""

    suffix = unique_suffix()
    async with AsyncSessionLocal() as session:
        try:
            customer_service = CustomerService(session)
            instance_service = InstanceService(session)
            product_service = ProductService(session)

            channel = await customer_service.create(
                CreateCustomerCommand(name=f"P5渠道{suffix}", customer_type=CustomerType.CHANNEL.value),
                context=request_context("channel_create"),
            )
            end_customer = await customer_service.create(
                CreateCustomerCommand(
                    name=f"P5终客{suffix}",
                    customer_type=CustomerType.END_CUSTOMER.value,
                    parent_customer_id=channel.id,
                ),
                context=request_context("end_customer_create"),
            )
            product = await product_service.create(
                CreateProductCommand(code=f"p5-{suffix}", name=f"P5产品{suffix}"),
                context=request_context("product_create"),
            )
            instance = await instance_service.create(
                CreateInstanceCommand(
                    customer_id=end_customer.id,
                    product_id=product.id,
                    name=f"P5产品实例{suffix}",
                    environment="prod",
                ),
                context=request_context("scoped_instance_create"),
            )
            scoped_customers = await customer_service.list(
                CustomerQuery(customer_type=CustomerType.END_CUSTOMER.value, parent_customer_id=channel.id)
            )

            with pytest.raises(ContractPayloadInvalidError):
                await instance_service.create(
                    CreateInstanceCommand(customer_id=channel.id, product_id=product.id, name=f"P5渠道实例{suffix}"),
                    context=request_context("channel_instance_rejected"),
                )

            updated_owner = await customer_service.update(
                channel.id,
                UpdateCustomerCommand(customer_type=CustomerType.SALES.value, parent_customer_id=end_customer.id),
                context=request_context("owner_role_update"),
            )

            instance_product_id = instance.product_id
            scoped_customer_ids = {row.id for row in scoped_customers}
            updated_owner_type = updated_owner.customer_type
            updated_owner_parent = updated_owner.parent_customer_id
            await session.rollback()

            assert instance_product_id == product.id
            assert end_customer.id in scoped_customer_ids
            assert updated_owner_type == CustomerType.SALES.value
            assert updated_owner_parent is None
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_instance_service_crud_fingerprint_heartbeat_and_disable_guard() -> None:
    """验证实例 CRUD、指纹绑定、心跳回写和停用拒绝。"""

    suffix = unique_suffix()
    async with AsyncSessionLocal() as session:
        try:
            customer_service = CustomerService(session)
            instance_service = InstanceService(session)
            customer = await customer_service.create(
                CreateCustomerCommand(name=f"P5实例客户{suffix}"),
                context=request_context("instance_customer_create"),
            )
            instance = await instance_service.create(
                CreateInstanceCommand(
                    customer_id=customer.id,
                    name=f"待编辑实例{suffix}",
                    environment="staging",
                    contact="inst@example.com",
                    note="实例备注",
                ),
                context=request_context("instance_create"),
            )
            updated = await instance_service.update(
                instance.id,
                UpdateInstanceCommand(name=f"已编辑实例{suffix}", environment="prod", contact="prod@example.com", note="新备注"),
                context=request_context("instance_update"),
            )
            bound = await instance_service.bind_fingerprint(
                instance.id,
                fingerprint("a"),
                context=request_context("instance_bind_fingerprint"),
            )
            heartbeat_at = datetime.now(UTC).replace(microsecond=0)
            heartbeat = await instance_service.record_heartbeat(
                instance.id,
                current_version="v2.5.0",
                heartbeat_at=heartbeat_at,
                context=request_context("instance_heartbeat"),
            )
            listed = await instance_service.list(InstanceQuery(customer_id=customer.id, environment="prod", status="active"))
            detail = await instance_service.get(instance.id)

            disabled = await instance_service.disable(instance.id, context=request_context("instance_disable"))
            with pytest.raises(InstanceDisabledOrLicenseRevokedError) as guard_error:
                await instance_service.assert_active(instance.id, context=request_context("instance_disabled_guard"))
            with pytest.raises(DisabledResourceConflictError):
                await instance_service.disable(instance.id, context=request_context("instance_disable_again"))
            with pytest.raises(ContractPayloadInvalidError):
                await instance_service.bind_fingerprint(instance.id, "raw-mac-address", context=request_context("bad_fingerprint"))
            with pytest.raises(ResourceNotFoundError):
                await instance_service.update(f"inst_missing_{suffix}", UpdateInstanceCommand(name="missing"), context=request_context("missing_instance"))
            audit_rows = await AuditService(session).search(AuditQuery(instance_id=instance.id))

            updated_name = updated.name
            bound_fingerprint = bound.machine_fingerprint_hash
            heartbeat_version = heartbeat.current_version
            heartbeat_time = heartbeat.last_heartbeat_at
            listed_ids = {row.id for row in listed}
            detail_id = detail.id
            disabled_status = disabled.status
            audit_actions = {row.action for row in audit_rows}
            audit_results = {(row.action, row.result) for row in audit_rows}
            await session.rollback()

            assert updated_name == f"已编辑实例{suffix}"
            assert bound_fingerprint == fingerprint("a")
            assert heartbeat_version == "v2.5.0"
            assert heartbeat_time is not None
            assert heartbeat_time.replace(tzinfo=UTC) == heartbeat_at
            assert instance.id in listed_ids
            assert detail_id == instance.id
            assert disabled_status == "disabled"
            assert guard_error.value.error_code == "LIC-1003"
            assert {
                "instance.create",
                "instance.update",
                "instance.bind_fingerprint",
                "instance.heartbeat",
                "instance.disable",
            } <= audit_actions
            assert ("license.activate", "failure") in audit_results
            assert ("instance.bind_fingerprint", "failure") in audit_results
        finally:
            await session.rollback()


def main() -> None:
    """演示 P5 测试文件路径。"""

    print(__file__)


if __name__ == "__main__":
    main()
