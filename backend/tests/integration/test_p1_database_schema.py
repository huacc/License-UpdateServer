"""P1 数据库模型与迁移验收测试。

这些测试依赖真实执行后的 SQLite 数据库，不使用内存假库。
执行顺序建议：
1. `alembic upgrade head`
2. `OPS_ADMIN_PASSWORD=... python -m app.bootstrap.seed_admin`
3. `pytest tests/integration/test_p1_database_schema.py`
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import DateTime, JSON, create_engine, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.base import Base
from app.infrastructure.database.models import Admin, AuditLog, Customer, Instance, Lease, License, RequestNonce
from app.infrastructure.database.session import AsyncSessionLocal
from app.settings import settings


TEST_ROOT = Path(__file__).resolve().parent.parent


def test_model_metadata_contains_12_business_tables() -> None:
    """验证 ORM metadata 收集了 12 张业务表。"""

    expected_tables = {
        "customers",
        "instances",
        "licenses",
        "leases",
        "activation_codes",
        "versions",
        "download_tokens",
        "audit_logs",
        "admins",
        "admin_sessions",
        "instance_tokens",
        "request_nonces",
    }
    assert set(Base.metadata.tables.keys()) == expected_tables


def test_orm_uses_generic_json_and_timezone_datetime() -> None:
    """验证 ORM 使用通用 JSON 与 DateTime(timezone=True)。"""

    assert isinstance(License.__table__.c.features.type, JSON)
    assert isinstance(License.__table__.c.degradation_policy.type, JSON)
    assert isinstance(License.__table__.c.signed_payload.type, JSON)
    assert isinstance(License.__table__.c.issued_at.type, DateTime)
    assert License.__table__.c.issued_at.type.timezone is True


def test_license_and_lease_are_physically_separated() -> None:
    """验证续租表不包含 `expires_at`，从结构上隔离续租与续期。"""

    assert "expires_at" in License.__table__.columns
    assert "expires_at" not in Lease.__table__.columns
    assert {"license_id", "lease_version"} == {
        column.name
        for constraint in Lease.__table__.constraints
        if constraint.name == "uk_leases_license_version"
        for column in constraint.columns
    }


def test_audit_log_model_has_no_update_or_delete_methods() -> None:
    """验证审计 ORM 模型不暴露 update/delete 方法。"""

    assert not hasattr(AuditLog, "update")
    assert not hasattr(AuditLog, "delete")


def test_sqlite_database_has_12_tables_and_required_columns() -> None:
    """验证 Alembic 在 SQLite 中创建了 12 张业务表和关键字段。"""

    engine = create_engine(settings.sync_database_url)
    inspector = inspect(engine)
    business_tables = set(inspector.get_table_names()) - {"alembic_version"}
    assert len(business_tables) == 12

    license_columns = {column["name"] for column in inspector.get_columns("licenses")}
    assert {"fingerprint_schema_version", "factor_hashes", "machine_fingerprint_hash", "degradation_policy", "signed_payload"} <= license_columns

    instance_columns = {column["name"] for column in inspector.get_columns("instances")}
    assert {"machine_fingerprint_hash", "last_heartbeat_at", "current_version", "status"} <= instance_columns

    version_columns = {column["name"] for column in inspector.get_columns("versions")}
    assert {"release_sequence", "rollback_allowed", "db_migration", "signed_manifest", "state"} <= version_columns


def test_sqlite_database_has_required_unique_constraints() -> None:
    """验证迁移创建了关键唯一约束和复合主键。"""

    engine = create_engine(settings.sync_database_url)
    inspector = inspect(engine)

    lease_uniques = {constraint["name"] for constraint in inspector.get_unique_constraints("leases")}
    activation_uniques = {constraint["name"] for constraint in inspector.get_unique_constraints("activation_codes")}
    version_uniques = {constraint["name"] for constraint in inspector.get_unique_constraints("versions")}
    request_nonce_pk = inspector.get_pk_constraint("request_nonces")
    instance_token_pk = inspector.get_pk_constraint("instance_tokens")
    admin_session_pk = inspector.get_pk_constraint("admin_sessions")

    assert "uk_leases_license_version" in lease_uniques
    assert "uk_activation_codes_code_hash" in activation_uniques
    assert "uk_versions_release_sequence" in version_uniques
    assert request_nonce_pk["constrained_columns"] == ["instance_id", "nonce"]
    assert instance_token_pk["constrained_columns"] == ["token_hash"]
    assert admin_session_pk["constrained_columns"] == ["session_hash"]


async def test_seed_script_created_admin_and_demo_data() -> None:
    """验证种子脚本已创建管理员、示例客户和实例。"""

    async with AsyncSessionLocal() as session:
        assert isinstance(session, AsyncSession)
        admin = await session.get(Admin, "admin")
        customer = await session.get(Customer, "cust_demo")
        instance = await session.get(Instance, "inst_demo_prod")
        admins = (await session.scalars(select(Admin))).all()

    assert admin is not None
    assert admin.password_hash.startswith("$argon2")
    assert admin.password_hash != "P1_Test_Admin_123!"
    assert len(admins) == 1
    assert customer is not None
    assert instance is not None


def test_request_nonce_model_uses_composite_primary_key() -> None:
    """验证 request_nonces ORM 复合主键与契约防重放一致。"""

    primary_key_columns = [column.name for column in RequestNonce.__table__.primary_key.columns]
    assert primary_key_columns == ["instance_id", "nonce"]


def main() -> None:
    """打印测试文件定位信息。"""

    print(TEST_ROOT)


if __name__ == "__main__":
    main()
