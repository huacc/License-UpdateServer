"""创建 MC-OPS 初始 12 张业务表。

Revision ID: 0001_initial
Revises:
Create Date: 2026-06-11
"""

from __future__ import annotations

import logging
from typing import Sequence

from alembic import op
import sqlalchemy as sa


logger = logging.getLogger(__name__)

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """创建初始表结构。"""

    logger.info("执行 0001_initial upgrade，意图=创建 MC-OPS 初始 12 张表")
    op.create_table(
        "customers",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("contact", sa.String(length=200), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("idx_customers_status", "customers", ["status"])
    op.create_index("idx_customers_name", "customers", ["name"])

    op.create_table(
        "instances",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("customer_id", sa.String(length=40), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("environment", sa.String(length=20), nullable=True),
        sa.Column("contact", sa.String(length=200), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("machine_fingerprint_hash", sa.String(length=128), nullable=True),
        sa.Column("current_version", sa.String(length=40), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("idx_instances_customer", "instances", ["customer_id"])
    op.create_index("idx_instances_status", "instances", ["status"])
    op.create_index("idx_instances_fingerprint", "instances", ["machine_fingerprint_hash"])

    op.create_table(
        "licenses",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("customer_id", sa.String(length=40), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("instance_id", sa.String(length=40), sa.ForeignKey("instances.id"), nullable=False),
        sa.Column("edition", sa.String(length=20), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("max_users", sa.Integer(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("machine_fingerprint_hash", sa.String(length=128), nullable=False),
        sa.Column("fingerprint_schema_version", sa.String(length=8), nullable=False, server_default="1"),
        sa.Column("factor_hashes", sa.JSON(), nullable=True),
        sa.Column("lease_required", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("lease_interval_hours", sa.Integer(), nullable=True),
        sa.Column("grace_period_hours", sa.Integer(), nullable=True),
        sa.Column("degradation_policy", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="issued"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoke_reason", sa.Text(), nullable=True),
        sa.Column("signed_payload", sa.JSON(), nullable=False),
        sa.Column("key_id", sa.String(length=60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("idx_licenses_customer", "licenses", ["customer_id"])
    op.create_index("idx_licenses_instance", "licenses", ["instance_id"])
    op.create_index("idx_licenses_state", "licenses", ["state"])
    op.create_index("idx_licenses_expires", "licenses", ["expires_at"])

    op.create_table(
        "leases",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("license_id", sa.String(length=40), sa.ForeignKey("licenses.id"), nullable=False),
        sa.Column("instance_id", sa.String(length=40), sa.ForeignKey("instances.id"), nullable=False),
        sa.Column("lease_version", sa.Integer(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("server_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("license_id", "lease_version", name="uk_leases_license_version"),
    )
    op.create_index("idx_leases_license", "leases", ["license_id"])
    op.create_index("idx_leases_instance", "leases", ["instance_id"])

    op.create_table(
        "activation_codes",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("code_hash", sa.String(length=128), nullable=False),
        sa.Column("customer_id", sa.String(length=40), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("instance_id", sa.String(length=40), sa.ForeignKey("instances.id"), nullable=True),
        sa.Column("edition", sa.String(length=20), nullable=False),
        sa.Column("max_users", sa.Integer(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("validity_days", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="unused"),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("code_hash", name="uk_activation_codes_code_hash"),
    )
    op.create_index("idx_activation_codes_customer", "activation_codes", ["customer_id"])
    op.create_index("idx_activation_codes_status", "activation_codes", ["status"])

    op.create_table(
        "versions",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False, server_default="stable"),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("release_notes", sa.Text(), nullable=True),
        sa.Column("min_upgradable_version", sa.String(length=40), nullable=False),
        sa.Column("max_upgradable_version", sa.String(length=40), nullable=False),
        sa.Column("requires_feature", sa.String(length=60), nullable=True),
        sa.Column("release_sequence", sa.BigInteger(), nullable=False),
        sa.Column("rollback_allowed", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("file_name", sa.String(length=255), nullable=True),
        sa.Column("file_path", sa.String(length=500), nullable=True),
        sa.Column("size", sa.BigInteger(), nullable=True),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=True),
        sa.Column("db_migration", sa.JSON(), nullable=True),
        sa.Column("signed_manifest", sa.JSON(), nullable=True),
        sa.Column("key_id", sa.String(length=60), nullable=True),
        sa.Column("uploaded_by", sa.String(length=60), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("version", "platform", name="uk_versions_version_platform"),
        sa.UniqueConstraint("release_sequence", name="uk_versions_release_sequence"),
    )
    op.create_index("idx_versions_state", "versions", ["state"])
    op.create_index("idx_versions_channel", "versions", ["channel"])

    op.create_table(
        "download_tokens",
        sa.Column("token_hash", sa.String(length=128), primary_key=True),
        sa.Column("version_id", sa.String(length=40), sa.ForeignKey("versions.id"), nullable=False),
        sa.Column("instance_id", sa.String(length=40), sa.ForeignKey("instances.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("idx_download_tokens_version", "download_tokens", ["version_id"])
    op.create_index("idx_download_tokens_expires", "download_tokens", ["expires_at"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("request_id", sa.String(length=60), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("operator", sa.String(length=40), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("customer_id", sa.String(length=40), nullable=True),
        sa.Column("instance_id", sa.String(length=40), nullable=True),
        sa.Column("license_id", sa.String(length=40), nullable=True),
        sa.Column("version_id", sa.String(length=40), nullable=True),
        sa.Column("result", sa.String(length=20), nullable=False),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("params_digest", sa.String(length=500), nullable=True),
        sa.Column("failure_reason", sa.String(length=60), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
    )
    op.create_index("idx_audit_action", "audit_logs", ["action"])
    op.create_index("idx_audit_customer", "audit_logs", ["customer_id"])
    op.create_index("idx_audit_instance", "audit_logs", ["instance_id"])
    op.create_index("idx_audit_occurred", "audit_logs", ["occurred_at"])
    op.create_index("idx_audit_result", "audit_logs", ["result"])

    op.create_table(
        "admins",
        sa.Column("username", sa.String(length=60), primary_key=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )

    op.create_table(
        "admin_sessions",
        sa.Column("session_hash", sa.String(length=128), primary_key=True),
        sa.Column("username", sa.String(length=60), sa.ForeignKey("admins.username"), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("idx_admin_sessions_username", "admin_sessions", ["username"])
    op.create_index("idx_admin_sessions_expires", "admin_sessions", ["expires_at"])

    op.create_table(
        "instance_tokens",
        sa.Column("token_hash", sa.String(length=128), primary_key=True),
        sa.Column("instance_id", sa.String(length=40), sa.ForeignKey("instances.id"), nullable=False),
        sa.Column("license_id", sa.String(length=40), sa.ForeignKey("licenses.id"), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("rotated_from", sa.String(length=128), sa.ForeignKey("instance_tokens.token_hash"), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("idx_instance_tokens_instance", "instance_tokens", ["instance_id"])
    op.create_index("idx_instance_tokens_license", "instance_tokens", ["license_id"])
    op.create_index("idx_instance_tokens_status", "instance_tokens", ["status"])

    op.create_table(
        "request_nonces",
        sa.Column("instance_id", sa.String(length=40), primary_key=True),
        sa.Column("nonce", sa.String(length=64), primary_key=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("idx_request_nonces_seen", "request_nonces", ["seen_at"])


def downgrade() -> None:
    """删除初始表结构。"""

    logger.info("执行 0001_initial downgrade，意图=按依赖反序删除 MC-OPS 初始表")
    op.drop_index("idx_request_nonces_seen", table_name="request_nonces")
    op.drop_table("request_nonces")
    op.drop_index("idx_instance_tokens_status", table_name="instance_tokens")
    op.drop_index("idx_instance_tokens_license", table_name="instance_tokens")
    op.drop_index("idx_instance_tokens_instance", table_name="instance_tokens")
    op.drop_table("instance_tokens")
    op.drop_index("idx_admin_sessions_expires", table_name="admin_sessions")
    op.drop_index("idx_admin_sessions_username", table_name="admin_sessions")
    op.drop_table("admin_sessions")
    op.drop_table("admins")
    op.drop_index("idx_audit_result", table_name="audit_logs")
    op.drop_index("idx_audit_occurred", table_name="audit_logs")
    op.drop_index("idx_audit_instance", table_name="audit_logs")
    op.drop_index("idx_audit_customer", table_name="audit_logs")
    op.drop_index("idx_audit_action", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("idx_download_tokens_expires", table_name="download_tokens")
    op.drop_index("idx_download_tokens_version", table_name="download_tokens")
    op.drop_table("download_tokens")
    op.drop_index("idx_versions_channel", table_name="versions")
    op.drop_index("idx_versions_state", table_name="versions")
    op.drop_table("versions")
    op.drop_index("idx_activation_codes_status", table_name="activation_codes")
    op.drop_index("idx_activation_codes_customer", table_name="activation_codes")
    op.drop_table("activation_codes")
    op.drop_index("idx_leases_instance", table_name="leases")
    op.drop_index("idx_leases_license", table_name="leases")
    op.drop_table("leases")
    op.drop_index("idx_licenses_expires", table_name="licenses")
    op.drop_index("idx_licenses_state", table_name="licenses")
    op.drop_index("idx_licenses_instance", table_name="licenses")
    op.drop_index("idx_licenses_customer", table_name="licenses")
    op.drop_table("licenses")
    op.drop_index("idx_instances_fingerprint", table_name="instances")
    op.drop_index("idx_instances_status", table_name="instances")
    op.drop_index("idx_instances_customer", table_name="instances")
    op.drop_table("instances")
    op.drop_index("idx_customers_name", table_name="customers")
    op.drop_index("idx_customers_status", table_name="customers")
    op.drop_table("customers")


def main() -> None:
    """打印当前迁移版本。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行迁移文件示例，意图=展示 revision")
    print(revision)


if __name__ == "__main__":
    main()
