"""单管理员与最小演示数据种子脚本。

运行方式：
    OPS_ADMIN_PASSWORD=<初始化口令> python -m app.bootstrap.seed_admin

安全约束：
- 管理员口令只从环境变量读取，不写入 `.env.example` 或代码。
- 数据库只保存 argon2 哈希，不保存明文。
- 脚本幂等，重复运行不会重复插入管理员、客户或实例。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass

from argon2 import PasswordHasher
from sqlalchemy import select

from app.domain.value_objects.business_scope import DEFAULT_PRODUCT_ID, CustomerType
from app.infrastructure.database.models import Admin, Customer, Instance
from app.infrastructure.database.session import AsyncSessionLocal
from app.services.business_scope_service import BusinessScopeService


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SeedResult:
    """种子脚本执行结果。"""

    admin_username: str
    admin_created: bool
    demo_customer_created: bool
    demo_instance_created: bool
    admin_count: int
    customer_count: int
    instance_count: int


async def ensure_admin(username: str, password: str | None) -> bool:
    """确保单管理员存在。

    核心逻辑：
    - 如果管理员已存在，直接返回，不修改密码，保证脚本幂等。
    - 如果管理员不存在，必须通过环境变量提供口令，并写入 argon2 哈希。
    """

    logger.info("执行管理员种子检查，意图=确保 admins 表存在单管理员且口令哈希化")
    async with AsyncSessionLocal() as session:
        async with session.begin():
            existing = await session.get(Admin, username)
            if existing is not None:
                logger.info("管理员已存在，意图=保持幂等不重复插入", extra={"username": username})
                return False
            if not password:
                raise RuntimeError("首次创建管理员必须设置 OPS_ADMIN_PASSWORD 环境变量")
            password_hash = PasswordHasher().hash(password)
            session.add(Admin(username=username, password_hash=password_hash))
            logger.info("管理员已创建，意图=写入 argon2 哈希而非明文", extra={"username": username})
            return True


async def ensure_demo_customer_and_instance() -> tuple[bool, bool]:
    """确保最小示例客户与实例存在。

    这些数据只用于后续联调起步，不包含敏感凭据。
    """

    logger.info("执行示例客户与实例种子检查，意图=提供后续联调最小台账数据")
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await BusinessScopeService(session).ensure_default_records()
            customer_created = False
            instance_created = False

            customer = await session.get(Customer, "cust_demo")
            if customer is None:
                session.add(
                    Customer(
                        id="cust_demo",
                        name="示例客户",
                        customer_type=CustomerType.END_CUSTOMER.value,
                        contact="ops@example.local",
                        note="P1 种子脚本生成的示例客户",
                    )
                )
                customer_created = True
                logger.info("示例客户已创建，意图=为后续客户实例流程提供最小数据")

            instance = await session.get(Instance, "inst_demo_prod")
            if instance is None:
                session.add(
                    Instance(
                        id="inst_demo_prod",
                        customer_id="cust_demo",
                        product_id=DEFAULT_PRODUCT_ID,
                        name="生产实例",
                        environment="prod",
                        contact="ops@example.local",
                        note="P1 种子脚本生成的示例实例",
                    )
                )
                instance_created = True
                logger.info("示例实例已创建，意图=为后续签发流程提供最小实例")

            return customer_created, instance_created


async def count_table_rows() -> tuple[int, int, int]:
    """统计种子相关表行数。"""

    logger.info("统计种子表行数，意图=为验收提供真实数据库结果")
    async with AsyncSessionLocal() as session:
        admin_count = len((await session.scalars(select(Admin))).all())
        customer_count = len((await session.scalars(select(Customer))).all())
        instance_count = len((await session.scalars(select(Instance))).all())
        return admin_count, customer_count, instance_count


async def seed() -> SeedResult:
    """执行完整种子流程。"""

    logger.info("开始执行 P1 种子脚本，意图=初始化单管理员与最小演示台账")
    username = os.getenv("OPS_ADMIN_USERNAME", "admin")
    password = os.getenv("OPS_ADMIN_PASSWORD")
    admin_created = await ensure_admin(username=username, password=password)
    customer_created, instance_created = await ensure_demo_customer_and_instance()
    admin_count, customer_count, instance_count = await count_table_rows()
    return SeedResult(
        admin_username=username,
        admin_created=admin_created,
        demo_customer_created=customer_created,
        demo_instance_created=instance_created,
        admin_count=admin_count,
        customer_count=customer_count,
        instance_count=instance_count,
    )


def main() -> None:
    """命令行入口。"""

    logging.basicConfig(level=logging.INFO)
    result = asyncio.run(seed())
    print(json.dumps(result.__dict__, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
