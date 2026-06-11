"""P15 真实联调环境准备脚本。

用途：
    在独立 SQLite 数据库中准备真实后端联调所需的最小数据。

安全约束：
    1. 只允许操作 `p15_ops.db`，避免误清理开发库。
    2. 私钥只写入本地忽略目录 `backend/keys/`，不进入源码。
    3. 授权码只保存哈希，明文仅作为联调输入从脚本输出。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./p15_ops.db")
os.environ.setdefault("OPS_PRIVATE_KEY_PATH", "keys/p15_ops_private_key.pem")
os.environ.setdefault("OPS_KEY_ID", "p15-test-key")
os.environ.setdefault("STORAGE_PACKAGES_DIR", "storage/p15/packages")
os.environ.setdefault("STORAGE_LICENSES_DIR", "storage/p15/licenses")
os.environ.setdefault("ENVIRONMENT", "p15")

from app.infrastructure.database.base import Base  # noqa: E402
from app.domain.value_objects.business_scope import DEFAULT_PRODUCT_ID, CustomerType  # noqa: E402
from app.infrastructure.database.models import ActivationCode, Admin, Customer, Instance  # noqa: E402
from app.infrastructure.database.session import AsyncSessionLocal, engine  # noqa: E402
from app.modules.security.admin_auth import hash_admin_password  # noqa: E402
from app.modules.security.api_auth import credential_hash  # noqa: E402
from app.services.business_scope_service import BusinessScopeService  # noqa: E402
from app.settings import settings  # noqa: E402


logger = logging.getLogger(__name__)
FINGERPRINT = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
FACTOR_HASHES = {"cpu": "9f86d081884c7d65", "mac": "3b8c4f6e1b0a3978"}
ADMIN_USERNAME = "ops_admin"
ADMIN_PASSWORD = "ops_password"
PRIMARY_ACTIVATION_CODE = "activation-p15-primary"
DISABLED_ACTIVATION_CODE = "activation-p15-disabled"


def assert_p15_database() -> None:
    """确认当前配置只指向 P15 独立数据库。"""

    logger.info("校验 P15 数据库配置，意图=避免联调脚本误操作开发库")
    if "p15_ops.db" not in settings.database_url:
        raise RuntimeError("P15 准备脚本只允许使用 p15_ops.db")


def write_private_key() -> Path:
    """生成 P15 本地私钥文件，供真实签名链路使用。"""

    logger.info("写入 P15 测试私钥，意图=让真实后端 SigningService 可用")
    key_path = settings.ops_private_key_file
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_bytes = Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path.write_bytes(key_bytes)
    return key_path


async def reset_schema() -> None:
    """重建 P15 数据库 schema。"""

    logger.info("重建 P15 数据库 schema，意图=保证每次联调从干净状态开始")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)


async def seed_data() -> dict[str, Any]:
    """写入 P15 联调最小业务数据。"""

    logger.info("写入 P15 种子数据，意图=支撑管理面和对客面真实联调")
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await BusinessScopeService(session).ensure_default_records()
            session.add(Admin(username=ADMIN_USERNAME, password_hash=hash_admin_password(ADMIN_PASSWORD)))
            session.add(
                Customer(
                    id="cust_p15_seed",
                    name="P15种子客户",
                    customer_type=CustomerType.END_CUSTOMER.value,
                    contact="p15-ops@example.com",
                    note="P15真实联调种子客户",
                    status="active",
                )
            )
            session.add(
                Instance(
                    id="inst_p15_seed",
                    customer_id="cust_p15_seed",
                    product_id=DEFAULT_PRODUCT_ID,
                    name="P15种子实例",
                    environment="prod",
                    contact="p15-ops@example.com",
                    note="P15真实联调种子实例",
                    status="active",
                    machine_fingerprint_hash=FINGERPRINT,
                    current_version="v8.0.0",
                    last_heartbeat_at=now,
                )
            )
            session.add(
                Instance(
                    id="inst_p15_offline",
                    customer_id="cust_p15_seed",
                    product_id=DEFAULT_PRODUCT_ID,
                    name="P15离线实例",
                    environment="dr",
                    contact="p15-ops@example.com",
                    note="P15离线签发种子实例",
                    status="active",
                    current_version="v8.0.0",
                    last_heartbeat_at=now,
                )
            )
            for code_id, plaintext in (
                ("act_p15_primary", PRIMARY_ACTIVATION_CODE),
                ("act_p15_disabled", DISABLED_ACTIVATION_CODE),
            ):
                session.add(
                    ActivationCode(
                        id=code_id,
                        code_hash=credential_hash(plaintext),
                        customer_id="cust_p15_seed",
                        product_id=DEFAULT_PRODUCT_ID,
                        instance_id="inst_p15_seed",
                        edition="enterprise",
                        max_users=50,
                        features=["advanced_model", "download_feature", "batch_translation"],
                        validity_days=90,
                        status="unused",
                    )
                )
    return {
        "adminUsername": ADMIN_USERNAME,
        "adminPassword": ADMIN_PASSWORD,
        "customerId": "cust_p15_seed",
        "instanceId": "inst_p15_seed",
        "offlineInstanceId": "inst_p15_offline",
        "activationCode": PRIMARY_ACTIVATION_CODE,
        "disabledActivationCode": DISABLED_ACTIVATION_CODE,
        "fingerprint": FINGERPRINT,
        "factorHashes": FACTOR_HASHES,
        "databaseUrl": settings.database_url,
        "keyPath": settings.ops_private_key_path,
        "environment": settings.environment,
    }


async def prepare() -> dict[str, Any]:
    """执行完整 P15 联调环境准备流程。"""

    assert_p15_database()
    write_private_key()
    settings.storage_packages_path.mkdir(parents=True, exist_ok=True)
    settings.storage_licenses_path.mkdir(parents=True, exist_ok=True)
    await reset_schema()
    return await seed_data()


def main() -> None:
    """命令行入口。"""

    logging.basicConfig(level=logging.INFO)
    result = asyncio.run(prepare())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
