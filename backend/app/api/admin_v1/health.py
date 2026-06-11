"""管理面健康检查接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.api.admin_v1.schemas import AdminHealthData, AdminHealthResponse, HealthCheckItem
from app.api.middleware.request_context import get_request_id_from_request
from app.infrastructure.database.models import AuditLog
from app.infrastructure.database.session import check_database_connection
from app.modules.security.keystore import KeyStore
from app.settings import settings


logger = logging.getLogger(__name__)
router = APIRouter(tags=["admin_v1"])


def utc_now_text() -> str:
    """生成 RFC3339 UTC 时间文本。"""

    logger.info("生成 UTC 时间文本，意图=为管理面健康检查返回服务端时间")
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@router.get("/health", response_model=AdminHealthResponse)
async def health(request: Request) -> AdminHealthResponse:
    """管理面健康检查接口。"""

    logger.info("调用管理面健康检查接口，意图=汇总数据库与基础组件状态")
    database_ok = await check_database_connection()
    storage_ok, storage_detail = check_storage_writable()
    keystore_ok, keystore_detail = check_keystore_loadable()
    recent_failure_count = await count_recent_failures()
    checks = [
        HealthCheckItem(
            name="database",
            status="ok" if database_ok else "error",
            detail="connected" if database_ok else "unavailable",
        ),
        HealthCheckItem(name="storage", status="ok" if storage_ok else "error", detail=storage_detail),
        HealthCheckItem(name="recentFailures", status="ok", detail=str(recent_failure_count)),
        HealthCheckItem(name="keystore", status="ok" if keystore_ok else "error", detail=keystore_detail),
    ]
    status = "ok" if database_ok and storage_ok and keystore_ok else "error"
    return AdminHealthResponse(
        data=AdminHealthData(
            status=status,
            environment=settings.environment,
            server_time=utc_now_text(),
            checks=checks,
        ),
        request_id=get_request_id_from_request(request),
    )


def check_storage_writable() -> tuple[bool, str]:
    """检查升级包与 License 存储目录是否可写。"""

    logger.info("检查存储目录可写性，意图=让管理健康检查反映真实文件系统状态")
    try:
        for directory in (settings.storage_packages_path, settings.storage_licenses_path):
            directory.mkdir(parents=True, exist_ok=True)
            probe = directory / ".health_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
        return True, "writable"
    except OSError:
        logger.exception("存储目录可写性检查失败，意图=暴露包或 License 文件存储故障")
        return False, "unwritable"


def check_keystore_loadable() -> tuple[bool, str]:
    """检查 KeyStore 是否可加载。"""

    logger.info("检查 KeyStore 加载状态，意图=确认签名密钥可用且不暴露私钥内容")
    try:
        key_ids = KeyStore.from_settings(settings).list_key_ids()
        return True, ",".join(key_ids)
    except Exception:
        logger.exception("KeyStore 加载失败，意图=健康检查暴露签名不可用")
        return False, "unavailable"


async def count_recent_failures() -> int:
    """统计最近 24 小时失败审计数量。"""

    logger.info("统计最近失败审计数量，意图=管理健康检查展示近期异常信号")
    from app.infrastructure.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        cutoff = datetime.now(UTC) - timedelta(hours=24)
        return int(
            await session.scalar(
                select(func.count()).select_from(AuditLog).where(AuditLog.result == "failure", AuditLog.occurred_at >= cutoff)
            )
            or 0
        )


def main() -> None:
    """演示管理面健康检查时间格式化。"""

    logging.basicConfig(level=logging.INFO)
    print(utc_now_text())


if __name__ == "__main__":
    main()
