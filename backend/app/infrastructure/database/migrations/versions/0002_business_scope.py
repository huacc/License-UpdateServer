"""新增产品、客户角色与客户产品绑定关系。

Revision ID: 0002_business_scope
Revises: 0001_initial
Create Date: 2026-06-11
"""

from __future__ import annotations

import logging
from typing import Sequence

from alembic import context, op
import sqlalchemy as sa

from app.domain.value_objects.business_scope import (
    DEFAULT_OWNER_CUSTOMER_ID,
    DEFAULT_OWNER_CUSTOMER_NAME,
    DEFAULT_PRODUCT_CODE,
    DEFAULT_PRODUCT_ID,
    DEFAULT_PRODUCT_NAME,
    CustomerType,
)


logger = logging.getLogger(__name__)

revision: str = "0002_business_scope"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _dialect_name() -> str:
    """读取当前迁移连接的数据库方言名称。"""

    logger.info("读取迁移数据库方言，意图=兼容 SQLite 与 PostgreSQL 的 upsert SQL")
    return context.get_context().dialect.name


def _insert_default_rows() -> None:
    """插入默认产品和默认直销归属方。"""

    logger.info("插入默认产品和默认直销归属，意图=兼容历史未显式指定产品的数据")
    if _dialect_name() == "postgresql":
        op.execute(
            sa.text(
                """
                INSERT INTO products (id, code, name, description, status, created_at, updated_at)
                VALUES (:id, :code, :name, :description, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                ON CONFLICT (id) DO NOTHING
                """
            ).bindparams(
                id=DEFAULT_PRODUCT_ID,
                code=DEFAULT_PRODUCT_CODE,
                name=DEFAULT_PRODUCT_NAME,
                description="系统默认产品，用于兼容历史客户、实例、License 与版本数据。",
            )
        )
        op.execute(
            sa.text(
                """
                INSERT INTO customers (id, name, customer_type, contact, note, status, created_at, updated_at)
                VALUES (:id, :name, :customer_type, NULL, :note, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                ON CONFLICT (id) DO NOTHING
                """
            ).bindparams(
                id=DEFAULT_OWNER_CUSTOMER_ID,
                name=DEFAULT_OWNER_CUSTOMER_NAME,
                customer_type=CustomerType.SALES.value,
                note="系统默认直销归属方，用于兼容未指定渠道或销售的最终客户。",
            )
        )
        return

    op.execute(
        sa.text(
            """
            INSERT OR IGNORE INTO products (id, code, name, description, status, created_at, updated_at)
            VALUES (:id, :code, :name, :description, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """
        ).bindparams(
            id=DEFAULT_PRODUCT_ID,
            code=DEFAULT_PRODUCT_CODE,
            name=DEFAULT_PRODUCT_NAME,
            description="系统默认产品，用于兼容历史客户、实例、License 与版本数据。",
        )
    )
    op.execute(
        sa.text(
            """
            INSERT OR IGNORE INTO customers (id, name, customer_type, contact, note, status, created_at, updated_at)
            VALUES (:id, :name, :customer_type, NULL, :note, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """
        ).bindparams(
            id=DEFAULT_OWNER_CUSTOMER_ID,
            name=DEFAULT_OWNER_CUSTOMER_NAME,
            customer_type=CustomerType.SALES.value,
            note="系统默认直销归属方，用于兼容未指定渠道或销售的最终客户。",
        )
    )


def _insert_default_bindings() -> None:
    """为历史最终客户插入默认产品绑定。"""

    logger.info("插入历史客户默认产品绑定，意图=补齐产品-最终客户-直销归属追溯链")
    if _dialect_name() == "postgresql":
        op.execute(
            sa.text(
                """
                INSERT INTO customer_product_bindings (
                    id, product_id, end_customer_id, owner_customer_id, status, note, created_at, updated_at
                )
                SELECT
                    'cpb_' || substr(id, 1, 24),
                    :product_id,
                    id,
                    :owner_customer_id,
                    'active',
                    '迁移生成的默认产品绑定',
                    CURRENT_TIMESTAMP,
                    CURRENT_TIMESTAMP
                FROM customers
                WHERE customer_type = :customer_type AND id <> :owner_customer_id
                ON CONFLICT (product_id, end_customer_id) DO NOTHING
                """
            ).bindparams(
                product_id=DEFAULT_PRODUCT_ID,
                owner_customer_id=DEFAULT_OWNER_CUSTOMER_ID,
                customer_type=CustomerType.END_CUSTOMER.value,
            )
        )
        return

    op.execute(
        sa.text(
            """
            INSERT OR IGNORE INTO customer_product_bindings (
                id, product_id, end_customer_id, owner_customer_id, status, note, created_at, updated_at
            )
            SELECT
                'cpb_' || substr(id, 1, 24),
                :product_id,
                id,
                :owner_customer_id,
                'active',
                '迁移生成的默认产品绑定',
                CURRENT_TIMESTAMP,
                CURRENT_TIMESTAMP
            FROM customers
            WHERE customer_type = :customer_type AND id <> :owner_customer_id
            """
        ).bindparams(
            product_id=DEFAULT_PRODUCT_ID,
            owner_customer_id=DEFAULT_OWNER_CUSTOMER_ID,
            customer_type=CustomerType.END_CUSTOMER.value,
        )
    )


def upgrade() -> None:
    """升级数据库结构。"""

    logger.info("执行 0002_business_scope upgrade，意图=新增产品、客户角色与产品绑定链路")
    op.create_table(
        "products",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("code", name="uk_products_code"),
    )
    op.create_index("idx_products_status", "products", ["status"])
    op.create_index("idx_products_code", "products", ["code"])

    with op.batch_alter_table("customers") as batch_op:
        batch_op.add_column(sa.Column("customer_type", sa.String(length=20), nullable=False, server_default=CustomerType.END_CUSTOMER.value))
        batch_op.add_column(sa.Column("parent_customer_id", sa.String(length=40), nullable=True))
        batch_op.create_foreign_key("fk_customers_parent_customer", "customers", ["parent_customer_id"], ["id"])
        batch_op.create_index("idx_customers_type", ["customer_type"])
        batch_op.create_index("idx_customers_parent", ["parent_customer_id"])

    _insert_default_rows()

    op.create_table(
        "customer_product_bindings",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("product_id", sa.String(length=40), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("end_customer_id", sa.String(length=40), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("owner_customer_id", sa.String(length=40), sa.ForeignKey("customers.id"), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("product_id", "end_customer_id", name="uk_customer_product_binding"),
    )
    op.create_index("idx_customer_product_product", "customer_product_bindings", ["product_id"])
    op.create_index("idx_customer_product_end_customer", "customer_product_bindings", ["end_customer_id"])
    op.create_index("idx_customer_product_owner", "customer_product_bindings", ["owner_customer_id"])
    op.create_index("idx_customer_product_status", "customer_product_bindings", ["status"])
    _insert_default_bindings()

    with op.batch_alter_table("instances") as batch_op:
        batch_op.add_column(
            sa.Column(
                "product_id",
                sa.String(length=40),
                sa.ForeignKey("products.id", name="fk_instances_product"),
                nullable=False,
                server_default=DEFAULT_PRODUCT_ID,
            )
        )
        batch_op.create_index("idx_instances_product", ["product_id"])

    with op.batch_alter_table("activation_codes") as batch_op:
        batch_op.add_column(
            sa.Column(
                "product_id",
                sa.String(length=40),
                sa.ForeignKey("products.id", name="fk_activation_codes_product"),
                nullable=False,
                server_default=DEFAULT_PRODUCT_ID,
            )
        )
        batch_op.create_index("idx_activation_codes_product", ["product_id"])

    with op.batch_alter_table("licenses") as batch_op:
        batch_op.add_column(
            sa.Column(
                "product_id",
                sa.String(length=40),
                sa.ForeignKey("products.id", name="fk_licenses_product"),
                nullable=False,
                server_default=DEFAULT_PRODUCT_ID,
            )
        )
        batch_op.add_column(
            sa.Column("owner_customer_id", sa.String(length=40), sa.ForeignKey("customers.id", name="fk_licenses_owner_customer"), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "customer_product_binding_id",
                sa.String(length=40),
                sa.ForeignKey("customer_product_bindings.id", name="fk_licenses_customer_product_binding"),
                nullable=True,
            )
        )
        batch_op.create_index("idx_licenses_product", ["product_id"])
        batch_op.create_index("idx_licenses_owner_customer", ["owner_customer_id"])
        batch_op.create_index("idx_licenses_customer_product_binding", ["customer_product_binding_id"])
    op.execute(
        sa.text(
            """
            UPDATE licenses
            SET
                owner_customer_id = :owner_customer_id,
                customer_product_binding_id = (
                    SELECT id
                    FROM customer_product_bindings
                    WHERE customer_product_bindings.product_id = licenses.product_id
                      AND customer_product_bindings.end_customer_id = licenses.customer_id
                    LIMIT 1
                )
            WHERE owner_customer_id IS NULL
            """
        ).bindparams(owner_customer_id=DEFAULT_OWNER_CUSTOMER_ID)
    )

    with op.batch_alter_table("versions") as batch_op:
        batch_op.add_column(
            sa.Column(
                "product_id",
                sa.String(length=40),
                sa.ForeignKey("products.id", name="fk_versions_product"),
                nullable=False,
                server_default=DEFAULT_PRODUCT_ID,
            )
        )
        batch_op.drop_constraint("uk_versions_version_platform", type_="unique")
        batch_op.create_unique_constraint("uk_versions_product_version_platform", ["product_id", "version", "platform"])
        batch_op.create_index("idx_versions_product", ["product_id"])


def downgrade() -> None:
    """回退数据库结构。"""

    logger.info("执行 0002_business_scope downgrade，意图=移除产品和客户归属扩展")
    with op.batch_alter_table("versions") as batch_op:
        batch_op.drop_index("idx_versions_product")
        batch_op.drop_constraint("uk_versions_product_version_platform", type_="unique")
        batch_op.create_unique_constraint("uk_versions_version_platform", ["version", "platform"])
        batch_op.drop_column("product_id")

    with op.batch_alter_table("licenses") as batch_op:
        batch_op.drop_index("idx_licenses_customer_product_binding")
        batch_op.drop_index("idx_licenses_owner_customer")
        batch_op.drop_index("idx_licenses_product")
        batch_op.drop_column("customer_product_binding_id")
        batch_op.drop_column("owner_customer_id")
        batch_op.drop_column("product_id")

    with op.batch_alter_table("activation_codes") as batch_op:
        batch_op.drop_index("idx_activation_codes_product")
        batch_op.drop_column("product_id")

    with op.batch_alter_table("instances") as batch_op:
        batch_op.drop_index("idx_instances_product")
        batch_op.drop_column("product_id")

    op.drop_index("idx_customer_product_status", table_name="customer_product_bindings")
    op.drop_index("idx_customer_product_owner", table_name="customer_product_bindings")
    op.drop_index("idx_customer_product_end_customer", table_name="customer_product_bindings")
    op.drop_index("idx_customer_product_product", table_name="customer_product_bindings")
    op.drop_table("customer_product_bindings")

    with op.batch_alter_table("customers") as batch_op:
        batch_op.drop_index("idx_customers_parent")
        batch_op.drop_index("idx_customers_type")
        batch_op.drop_column("parent_customer_id")
        batch_op.drop_column("customer_type")

    op.drop_index("idx_products_code", table_name="products")
    op.drop_index("idx_products_status", table_name="products")
    op.drop_table("products")


def main() -> None:
    """展示迁移版本号。"""

    logging.basicConfig(level=logging.INFO)
    print(revision)


if __name__ == "__main__":
    main()
