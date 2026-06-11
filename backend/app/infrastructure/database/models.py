"""数据库 ORM 模型定义。

本模块落实研发执行计划 P1.1 与 P1.2：
- 使用 SQLAlchemy 2.0 `Mapped` 风格定义 12 张表。
- JSON 字段统一使用 SQLAlchemy 通用 `JSON`，避免在 SQLite 阶段引入 PG 专有 `JSONB`。
- 时间字段统一使用 `DateTime(timezone=True)`，避免在 ORM 层写死 `TIMESTAMPTZ`。
- 表之间保留外键约束，但不配置级联删除，停用、吊销、审计追溯由应用层维护。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.value_objects.business_scope import DEFAULT_PRODUCT_ID, CustomerType
from app.infrastructure.database.base import Base


logger = logging.getLogger(__name__)


class Product(Base):
    """产品主数据表。

    一个 OPS 平台可以同时管理多个被授权产品。产品是实例、License 和版本发布
    的隔离维度，避免不同产品之间误签发、误升级或台账串线。
    """

    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("code", name="uk_products_code"),
        Index("idx_products_status", "status"),
        Index("idx_products_code", "code"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class Customer(Base):
    """客户表。

    设计意图：
    - 客户停用用 `status=disabled` 表示，不物理删除。
    - 保留客户与实例、License、审计的追溯关系。
    """

    __tablename__ = "customers"
    __table_args__ = (
        Index("idx_customers_status", "status"),
        Index("idx_customers_name", "name"),
        Index("idx_customers_type", "customer_type"),
        Index("idx_customers_parent", "parent_customer_id"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    customer_type: Mapped[str] = mapped_column(String(20), nullable=False, default=CustomerType.END_CUSTOMER.value, server_default=CustomerType.END_CUSTOMER.value)
    parent_customer_id: Mapped[str | None] = mapped_column(String(40), ForeignKey("customers.id"))
    contact: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class CustomerProductBinding(Base):
    """客户与产品授权关系表。

    该表记录“哪个最终客户使用哪个产品、归属哪个渠道或销售”。实例和 License
    会引用产品维度，License 额外保留绑定 ID，形成产品、最终客户、归属方与授权
    文件之间的可追溯链路。
    """

    __tablename__ = "customer_product_bindings"
    __table_args__ = (
        UniqueConstraint("product_id", "end_customer_id", name="uk_customer_product_binding"),
        Index("idx_customer_product_product", "product_id"),
        Index("idx_customer_product_end_customer", "end_customer_id"),
        Index("idx_customer_product_owner", "owner_customer_id"),
        Index("idx_customer_product_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    product_id: Mapped[str] = mapped_column(String(40), ForeignKey("products.id"), nullable=False)
    end_customer_id: Mapped[str] = mapped_column(String(40), ForeignKey("customers.id"), nullable=False)
    owner_customer_id: Mapped[str | None] = mapped_column(String(40), ForeignKey("customers.id"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class Instance(Base):
    """部署实例表。

    核心逻辑：
    - 只保存机器指纹摘要，不保存 MAC、序列号等硬件明文。
    - `current_version` 与 `last_heartbeat_at` 由后续 LeaseService 在续租流程中维护。
    """

    __tablename__ = "instances"
    __table_args__ = (
        Index("idx_instances_customer", "customer_id"),
        Index("idx_instances_product", "product_id"),
        Index("idx_instances_status", "status"),
        Index("idx_instances_fingerprint", "machine_fingerprint_hash"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(40), ForeignKey("customers.id"), nullable=False)
    product_id: Mapped[str] = mapped_column(String(40), ForeignKey("products.id"), nullable=False, default=DEFAULT_PRODUCT_ID, server_default=DEFAULT_PRODUCT_ID)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    environment: Mapped[str | None] = mapped_column(String(20))
    contact: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    machine_fingerprint_hash: Mapped[str | None] = mapped_column(String(128))
    current_version: Mapped[str | None] = mapped_column(String(40))
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class License(Base):
    """已签发 License 表。

    关键护栏：
    - `expires_at` 是续期边界，续租流程不应更新本表该字段。
    - `signed_payload` 保存已签名成品，重下载不重签。
    - `fingerprint_schema_version` 与 `factor_hashes` 供离线换机容忍核验。
    """

    __tablename__ = "licenses"
    __table_args__ = (
        Index("idx_licenses_customer", "customer_id"),
        Index("idx_licenses_product", "product_id"),
        Index("idx_licenses_owner_customer", "owner_customer_id"),
        Index("idx_licenses_customer_product_binding", "customer_product_binding_id"),
        Index("idx_licenses_instance", "instance_id"),
        Index("idx_licenses_state", "state"),
        Index("idx_licenses_expires", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(40), ForeignKey("customers.id"), nullable=False)
    product_id: Mapped[str] = mapped_column(String(40), ForeignKey("products.id"), nullable=False, default=DEFAULT_PRODUCT_ID, server_default=DEFAULT_PRODUCT_ID)
    owner_customer_id: Mapped[str | None] = mapped_column(String(40), ForeignKey("customers.id"))
    customer_product_binding_id: Mapped[str | None] = mapped_column(String(40), ForeignKey("customer_product_bindings.id"))
    instance_id: Mapped[str] = mapped_column(String(40), ForeignKey("instances.id"), nullable=False)
    edition: Mapped[str] = mapped_column(String(20), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_users: Mapped[int] = mapped_column(Integer, nullable=False)
    features: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    machine_fingerprint_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    fingerprint_schema_version: Mapped[str] = mapped_column(String(8), nullable=False, default="1", server_default="1")
    factor_hashes: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    lease_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    lease_interval_hours: Mapped[int | None] = mapped_column(Integer, default=168)
    grace_period_hours: Mapped[int | None] = mapped_column(Integer, default=336)
    degradation_policy: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="issued", server_default="issued")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(Text)
    signed_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    key_id: Mapped[str] = mapped_column(String(60), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class Lease(Base):
    """在线租约表。

    续租与续期的结构护栏：
    - 租约每次续租插入新行。
    - `(license_id, lease_version)` 唯一约束确保版本单调不重复。
    - 本表不包含也不更新 `licenses.expires_at`。
    """

    __tablename__ = "leases"
    __table_args__ = (
        UniqueConstraint("license_id", "lease_version", name="uk_leases_license_version"),
        Index("idx_leases_license", "license_id"),
        Index("idx_leases_instance", "instance_id"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    license_id: Mapped[str] = mapped_column(String(40), ForeignKey("licenses.id"), nullable=False)
    instance_id: Mapped[str] = mapped_column(String(40), ForeignKey("instances.id"), nullable=False)
    lease_version: Mapped[int] = mapped_column(Integer, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    server_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class ActivationCode(Base):
    """授权码表。

    授权码只存 SHA-256 等摘要，不存明文；消费时通过 CAS 更新 `status`。
    """

    __tablename__ = "activation_codes"
    __table_args__ = (
        UniqueConstraint("code_hash", name="uk_activation_codes_code_hash"),
        Index("idx_activation_codes_customer", "customer_id"),
        Index("idx_activation_codes_product", "product_id"),
        Index("idx_activation_codes_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    customer_id: Mapped[str] = mapped_column(String(40), ForeignKey("customers.id"), nullable=False)
    product_id: Mapped[str] = mapped_column(String(40), ForeignKey("products.id"), nullable=False, default=DEFAULT_PRODUCT_ID, server_default=DEFAULT_PRODUCT_ID)
    instance_id: Mapped[str | None] = mapped_column(String(40), ForeignKey("instances.id"))
    edition: Mapped[str] = mapped_column(String(20), nullable=False)
    max_users: Mapped[int] = mapped_column(Integer, nullable=False)
    features: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    validity_days: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="unused", server_default="unused")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class Version(Base):
    """版本与升级包表。

    `release_sequence` 是全局单调发布序号，供 LCS 防降级与防旧包重放。
    """

    __tablename__ = "versions"
    __table_args__ = (
        UniqueConstraint("product_id", "version", "platform", name="uk_versions_product_version_platform"),
        UniqueConstraint("release_sequence", name="uk_versions_release_sequence"),
        Index("idx_versions_product", "product_id"),
        Index("idx_versions_state", "state"),
        Index("idx_versions_channel", "channel"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    product_id: Mapped[str] = mapped_column(String(40), ForeignKey("products.id"), nullable=False, default=DEFAULT_PRODUCT_ID, server_default=DEFAULT_PRODUCT_ID)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="stable", server_default="stable")
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    release_notes: Mapped[str | None] = mapped_column(Text)
    min_upgradable_version: Mapped[str] = mapped_column(String(40), nullable=False)
    max_upgradable_version: Mapped[str] = mapped_column(String(40), nullable=False)
    requires_feature: Mapped[str | None] = mapped_column(String(60))
    release_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rollback_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    file_name: Mapped[str | None] = mapped_column(String(255))
    file_path: Mapped[str | None] = mapped_column(String(500))
    size: Mapped[int | None] = mapped_column(BigInteger)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    db_migration: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    signed_manifest: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    key_id: Mapped[str | None] = mapped_column(String(60))
    uploaded_by: Mapped[str | None] = mapped_column(String(60))
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class DownloadToken(Base):
    """下载授权令牌表。

    下载令牌只存摘要，并绑定版本、实例、过期时间和一次性使用状态。
    """

    __tablename__ = "download_tokens"
    __table_args__ = (
        Index("idx_download_tokens_version", "version_id"),
        Index("idx_download_tokens_expires", "expires_at"),
    )

    token_hash: Mapped[str] = mapped_column(String(128), primary_key=True)
    version_id: Mapped[str] = mapped_column(String(40), ForeignKey("versions.id"), nullable=False)
    instance_id: Mapped[str] = mapped_column(String(40), ForeignKey("instances.id"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class AuditLog(Base):
    """审计日志表。

    Append-only 语义：
    - ORM 模型只描述表结构。
    - 本阶段不提供 update/delete 方法。
    - 后续 AuditService 只应开放 insert/select 能力。
    """

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("idx_audit_action", "action"),
        Index("idx_audit_customer", "customer_id"),
        Index("idx_audit_instance", "instance_id"),
        Index("idx_audit_occurred", "occurred_at"),
        Index("idx_audit_result", "result"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(60), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    operator: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    customer_id: Mapped[str | None] = mapped_column(String(40))
    instance_id: Mapped[str | None] = mapped_column(String(40))
    license_id: Mapped[str | None] = mapped_column(String(40))
    version_id: Mapped[str | None] = mapped_column(String(40))
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64))
    params_digest: Mapped[str | None] = mapped_column(String(500))
    failure_reason: Mapped[str | None] = mapped_column(String(60))
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class Admin(Base):
    """管理员表。

    单管理员模型：用户名为主键，密码只保存 argon2 哈希。
    """

    __tablename__ = "admins"

    username: Mapped[str] = mapped_column(String(60), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class AdminSession(Base):
    """管理员会话表。

    该表补齐 P1 计划中“安全与审计表 5 张”的计数缺口，并为 P4 AdminAuthService
    的服务端会话分支预留持久化结构。会话明文不落库，只保存摘要。
    """

    __tablename__ = "admin_sessions"
    __table_args__ = (
        Index("idx_admin_sessions_username", "username"),
        Index("idx_admin_sessions_expires", "expires_at"),
    )

    session_hash: Mapped[str] = mapped_column(String(128), primary_key=True)
    username: Mapped[str] = mapped_column(String(60), ForeignKey("admins.username"), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class InstanceToken(Base):
    """实例 Bearer 凭据表。

    `token_hash` 是主键，明文 token 永不落库；轮换通过 `rotated_from` 记录链路。
    """

    __tablename__ = "instance_tokens"
    __table_args__ = (
        Index("idx_instance_tokens_instance", "instance_id"),
        Index("idx_instance_tokens_license", "license_id"),
        Index("idx_instance_tokens_status", "status"),
    )

    token_hash: Mapped[str] = mapped_column(String(128), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(40), ForeignKey("instances.id"), nullable=False)
    license_id: Mapped[str] = mapped_column(String(40), ForeignKey("licenses.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    rotated_from: Mapped[str | None] = mapped_column(String(128), ForeignKey("instance_tokens.token_hash"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class RequestNonce(Base):
    """防重放 nonce 表。

    `(instance_id, nonce)` 作为复合主键；重复插入即代表重放请求。
    """

    __tablename__ = "request_nonces"
    __table_args__ = (Index("idx_request_nonces_seen", "seen_at"),)

    instance_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64), primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


def main() -> None:
    """打印当前模型表名，用于人工快速确认模型加载情况。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行 ORM 模型示例，意图=展示 Base.metadata 已收集的表")
    print(sorted(Base.metadata.tables.keys()))


if __name__ == "__main__":
    main()
