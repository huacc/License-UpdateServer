"""P2 仓储基类集成验收测试。"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.infrastructure.database.models import AuditLog, Customer
from app.infrastructure.database.session import AsyncSessionLocal
from app.infrastructure.repositories import AuditRepository, CustomerRepository


@pytest.mark.asyncio
async def test_base_repository_async_crud_with_real_sqlite() -> None:
    """验证基础仓储在真实 SQLite 数据库上完成异步 CRUD。"""

    customer_id = f"cust_p2_{uuid4().hex[:12]}"
    async with AsyncSessionLocal() as session:
        repository = CustomerRepository(session)
        created = await repository.add(Customer(id=customer_id, name="P2 仓储测试客户", status="active"))
        fetched = await repository.get(customer_id)
        updated = await repository.update(fetched, note="P2 更新验证")  # type: ignore[arg-type]
        listed = await repository.list(limit=10, offset=0)
        created_id = created.id
        fetched_exists = fetched is not None
        updated_note = updated.note
        listed_contains_created = any(item.id == customer_id for item in listed)
        await repository.delete(updated)
        deleted = await repository.get(customer_id)
        deleted_missing = deleted is None
        await session.rollback()

    assert created_id == customer_id
    assert fetched_exists is True
    assert updated_note == "P2 更新验证"
    assert listed_contains_created is True
    assert deleted_missing is True


@pytest.mark.asyncio
async def test_audit_repository_is_append_only_with_real_sqlite() -> None:
    """验证审计仓储只追加、不提供 update/delete。"""

    audit_id = f"audit_p2_{uuid4().hex[:12]}"
    audit_action = f"p2.repository_check_{uuid4().hex[:12]}"
    async with AsyncSessionLocal() as session:
        repository = AuditRepository(session)
        appended = await repository.append(
            AuditLog(
                id=audit_id,
                request_id="req_p2_audit",
                operator="admin",
                action=audit_action,
                result="success",
            )
        )
        fetched = await repository.get(audit_id)
        listed = await repository.search(action=audit_action, limit=10, offset=0)
        appended_id = appended.id
        fetched_exists = fetched is not None
        listed_contains_appended = any(item.id == audit_id for item in listed)
        await session.rollback()

    assert appended_id == audit_id
    assert fetched_exists is True
    assert listed_contains_appended is True
    assert not hasattr(repository, "update")
    assert not hasattr(repository, "delete")


def main() -> None:
    """演示 P2 仓储测试文件名称。"""

    print(__file__)


if __name__ == "__main__":
    main()
