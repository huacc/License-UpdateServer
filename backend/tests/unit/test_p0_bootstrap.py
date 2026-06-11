"""P0 工程初始化阶段验收测试。

这些测试只覆盖 P0 骨架、配置、路由、数据库连接能力，不进入 P1 数据模型。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.session import check_database_connection, get_db
from app.main import app
from app.settings import Settings, settings


TEST_ROOT = Path(__file__).resolve().parent.parent
BACKEND_ROOT = TEST_ROOT.parent


def write_test_ops_private_key() -> tuple[Path, bytes | None]:
    """写入健康检查测试用 OPS 私钥，并返回测试前原始内容。"""

    key_path = settings.ops_private_key_file
    key_path.parent.mkdir(parents=True, exist_ok=True)
    original_bytes = key_path.read_bytes() if key_path.exists() else None
    key_bytes = Ed25519PrivateKey.generate().private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path.write_bytes(key_bytes)
    return key_path, original_bytes


def restore_test_ops_private_key(key_path: Path, original_bytes: bytes | None) -> None:
    """恢复健康检查测试前的 OPS 私钥文件状态。"""

    if original_bytes is None:
        key_path.unlink(missing_ok=True)
        return
    key_path.write_bytes(original_bytes)


def test_env_example_contains_all_required_config_items() -> None:
    """验证 `.env.example` 覆盖 P0.1 要求的全部配置项。"""

    required_items = {
        "DATABASE_URL",
        "OPS_PRIVATE_KEY_PATH",
        "OPS_KEY_ID",
        "STORAGE_PACKAGES_DIR",
        "STORAGE_LICENSES_DIR",
        "DOWNLOAD_TOKEN_TTL_SECONDS",
        "INSTANCE_TOKEN_GRACE_SECONDS",
        "NONCE_FRESHNESS_WINDOW_SECONDS",
        "NONCE_CLEANUP_INTERVAL_SECONDS",
        "ADMIN_SESSION_TTL_SECONDS",
        "ADMIN_LOGIN_MAX_FAILED_ATTEMPTS",
        "ADMIN_LOGIN_LOCK_SECONDS",
        "ENVIRONMENT",
        "DEV_ALLOW_HMAC",
        "LOG_LEVEL",
    }
    content = (BACKEND_ROOT / ".env.example").read_text(encoding="utf-8")
    missing_items = {item for item in required_items if f"{item}=" not in content}
    assert not missing_items


def test_directory_structure_matches_p0_plan() -> None:
    """验证后端详设 §4 的关键目录与文件已经创建。"""

    required_dirs = [
        "app/api/contract_v1",
        "app/api/admin_v1",
        "app/api/middleware",
        "app/services",
        "app/domain/entities",
        "app/domain/value_objects",
        "app/domain/rules",
        "app/modules/security",
        "app/modules/machinecode",
        "app/modules/package",
        "app/modules/observability",
        "app/infrastructure/database/migrations",
        "app/infrastructure/repositories",
        "app/tasks",
        "app/bootstrap",
        "tests/unit",
        "tests/integration",
        "tests/contract",
        "tests/e2e",
    ]
    required_files = [
        "pyproject.toml",
        ".env.example",
        "README.md",
        "alembic.ini",
        "app/main.py",
        "app/settings.py",
        "app/dependencies.py",
        "app/api/contract_v1/router.py",
        "app/api/contract_v1/schemas.py",
        "app/api/admin_v1/router.py",
        "app/api/admin_v1/schemas.py",
        "app/infrastructure/database/base.py",
        "app/infrastructure/database/session.py",
    ]
    assert all((BACKEND_ROOT / item).is_dir() for item in required_dirs)
    assert all((BACKEND_ROOT / item).is_file() for item in required_files)


def test_python_packages_have_init_files() -> None:
    """验证 app 与 tests 下的 Python 包都包含 `__init__.py`。"""

    package_roots = [BACKEND_ROOT / "app", BACKEND_ROOT / "tests"]
    missing = []
    for package_root in package_roots:
        for directory in [package_root, *[path for path in package_root.rglob("*") if path.is_dir()]]:
            has_python_file = any(child.suffix == ".py" for child in directory.iterdir())
            if has_python_file and not (directory / "__init__.py").is_file():
                missing.append(directory.relative_to(BACKEND_ROOT).as_posix())
    assert not missing


def test_contract_and_admin_schemas_are_physically_separated() -> None:
    """验证对客 DTO 与管理 DTO 物理分离。"""

    contract_schema = BACKEND_ROOT / "app/api/contract_v1/schemas.py"
    admin_schema = BACKEND_ROOT / "app/api/admin_v1/schemas.py"
    assert contract_schema.is_file()
    assert admin_schema.is_file()
    assert contract_schema.resolve() != admin_schema.resolve()


def test_settings_defaults_and_sync_url_generation() -> None:
    """验证默认配置、SQLite/PG 双格式和同步连接串生成。"""

    assert settings.download_token_ttl_seconds == 3600
    assert settings.nonce_freshness_window_seconds == 300
    assert settings.admin_session_ttl_seconds == 28800
    assert settings.dev_allow_hmac is False
    assert settings.database_url.startswith("sqlite+aiosqlite://")
    assert settings.sync_database_url.startswith("sqlite://")

    pg_settings = Settings(database_url="postgresql+asyncpg://user:pass@localhost:5432/ops")
    assert pg_settings.sync_database_url == "postgresql://user:pass@localhost:5432/ops"


def test_settings_can_be_overridden_by_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """验证配置可以被环境变量覆盖。"""

    monkeypatch.setenv("DOWNLOAD_TOKEN_TTL_SECONDS", "7200")
    overridden = Settings()
    assert overridden.download_token_ttl_seconds == 7200


@pytest.mark.asyncio
async def test_health_endpoints_and_swagger_are_available() -> None:
    """验证双 API 面健康检查与 Swagger UI 可访问。"""

    key_path, original_key = write_test_ops_private_key()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            contract_response = await client.get("/api/contract/v1/health")
            admin_response = await client.get("/admin/api/v1/health")
            docs_response = await client.get("/docs")
    finally:
        restore_test_ops_private_key(key_path, original_key)

    assert contract_response.status_code == 200
    assert contract_response.json()["status"] == "ok"
    assert "server_time" in contract_response.json()

    assert admin_response.status_code == 200
    assert admin_response.json()["success"] is True
    assert admin_response.json()["data"]["status"] == "ok"
    assert "requestId" in admin_response.json()
    assert any(item["name"] == "database" and item["status"] == "ok" for item in admin_response.json()["data"]["checks"])

    assert docs_response.status_code == 200


@pytest.mark.asyncio
async def test_database_connection_and_get_db_dependency() -> None:
    """验证 SQLite 异步连接与 get_db 依赖可用。"""

    assert await check_database_connection() is True

    generator = get_db()
    session = await anext(generator)
    try:
        assert isinstance(session, AsyncSession)
        result = await session.execute(text("SELECT 1"))
        assert result.scalar_one() == 1
    finally:
        await generator.aclose()
