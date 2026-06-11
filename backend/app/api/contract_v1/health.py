"""对客面健康检查接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter

from app.api.contract_v1.schemas import ContractHealthResponse


logger = logging.getLogger(__name__)
router = APIRouter(tags=["contract_v1"])


def utc_now_text() -> str:
    """生成 RFC3339 UTC 时间文本。"""

    logger.info("生成 UTC 时间文本，意图=为对客健康检查返回可信服务端时间")
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@router.get("/health", response_model=ContractHealthResponse)
async def health() -> ContractHealthResponse:
    """对客轻量探活接口。"""

    logger.info("调用对客健康检查接口，意图=返回 OPS 轻量可用状态")
    return ContractHealthResponse(status="ok", server_time=utc_now_text())


def main() -> None:
    """演示 UTC 时间格式化。"""

    logging.basicConfig(level=logging.INFO)
    print(utc_now_text())


if __name__ == "__main__":
    main()
