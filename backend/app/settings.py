"""全局配置读取模块。

本模块只负责从环境变量与 `.env` 文件读取配置，并把所有文件路径统一解析到后端根目录下。
后续业务代码必须通过 `settings` 访问配置，避免在代码里写死本机绝对路径。
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


logger = logging.getLogger(__name__)
BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """MC-OPS 全局配置。

    设计意图：
    1. 所有配置项均来自环境变量或 `.env`，业务代码不写死配置。
    2. SQLite 与 PostgreSQL 都使用 SQLAlchemy 异步连接串，应用代码不感知数据库类型差异。
    3. 文件路径配置只接受相对路径，并统一解析到后端根目录，避免本机绝对路径进入代码。
    """

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = Field(default="sqlite+aiosqlite:///./ops.db")
    ops_private_key_path: str = Field(default="keys/ops_private_key.pem")
    ops_key_id: str = Field(default="local-dev-key")
    storage_packages_dir: str = Field(default="storage/packages")
    storage_licenses_dir: str = Field(default="storage/licenses")
    download_token_ttl_seconds: int = Field(default=3600)
    instance_token_grace_seconds: int = Field(default=604800)
    nonce_freshness_window_seconds: int = Field(default=300)
    nonce_cleanup_interval_seconds: int = Field(default=3600)
    admin_session_ttl_seconds: int = Field(default=28800)
    admin_login_max_failed_attempts: int = Field(default=5)
    admin_login_lock_seconds: int = Field(default=900)
    environment: str = Field(default="local")
    dev_allow_hmac: bool = Field(default=False)
    log_level: str = Field(default="INFO")

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """校验数据库连接串格式。"""

        logger.info("校验数据库连接串，意图=确保应用只使用支持的异步数据库驱动")
        allowed_prefixes = ("sqlite+aiosqlite://", "postgresql+asyncpg://")
        if not value.startswith(allowed_prefixes):
            raise ValueError("DATABASE_URL 必须使用 sqlite+aiosqlite 或 postgresql+asyncpg 连接串")
        return value

    @field_validator(
        "download_token_ttl_seconds",
        "instance_token_grace_seconds",
        "nonce_freshness_window_seconds",
        "nonce_cleanup_interval_seconds",
        "admin_session_ttl_seconds",
        "admin_login_max_failed_attempts",
        "admin_login_lock_seconds",
    )
    @classmethod
    def validate_positive_seconds(cls, value: int) -> int:
        """校验秒级配置必须为正数。"""

        logger.info("校验秒级配置，意图=避免令牌、会话、防重放窗口出现无效时间")
        if value <= 0:
            raise ValueError("秒级配置必须大于 0")
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        """校验日志级别配置。"""

        logger.info("校验日志级别配置，意图=确保结构化日志使用标准级别")
        level = value.upper()
        allowed_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if level not in allowed_levels:
            raise ValueError("LOG_LEVEL 必须是 DEBUG/INFO/WARNING/ERROR/CRITICAL 之一")
        return level

    @property
    def backend_root(self) -> Path:
        """返回后端根目录。"""

        logger.info("读取后端根目录，意图=为相对文件路径提供统一基准")
        return BACKEND_ROOT

    @property
    def sync_database_url(self) -> str:
        """生成同步数据库连接串，供 Alembic 等同步工具使用。"""

        logger.info("生成同步数据库连接串，意图=为 Alembic 迁移预留同步连接入口")
        if self.database_url.startswith("sqlite+aiosqlite://"):
            return self.database_url.replace("sqlite+aiosqlite://", "sqlite://", 1)
        if self.database_url.startswith("postgresql+asyncpg://"):
            return self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        raise ValueError("不支持的 DATABASE_URL")

    def resolve_backend_path(self, value: str) -> Path:
        """把配置中的相对路径解析为后端根目录下的真实路径。"""

        logger.info("解析后端相对路径，意图=统一文件路径基准并避免写死本机绝对路径")
        path = Path(value)
        if path.is_absolute():
            raise ValueError("文件路径配置必须使用相对路径，禁止使用本机绝对路径")
        return (self.backend_root / path).resolve()

    @property
    def ops_private_key_file(self) -> Path:
        """返回 OPS 私钥文件路径。"""

        return self.resolve_backend_path(self.ops_private_key_path)

    @property
    def storage_packages_path(self) -> Path:
        """返回升级包存储目录。"""

        return self.resolve_backend_path(self.storage_packages_dir)

    @property
    def storage_licenses_path(self) -> Path:
        """返回 License 文件存储目录。"""

        return self.resolve_backend_path(self.storage_licenses_dir)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """加载并缓存全局配置。"""

    logger.info("加载全局配置，意图=为应用启动和业务模块提供统一配置对象")
    return Settings()


settings = get_settings()


def main() -> None:
    """演示当前模块的配置读取能力。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行配置模块示例，意图=展示数据库连接串与同步连接串")
    print(settings.database_url)
    print(settings.sync_database_url)


if __name__ == "__main__":
    main()
