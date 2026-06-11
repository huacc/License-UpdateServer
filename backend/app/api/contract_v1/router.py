"""对客面路由汇总。"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from app.api.contract_v1 import downloads, health, licenses, updates


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/contract/v1", tags=["contract_v1"])
router.include_router(health.router)
router.include_router(licenses.router)
router.include_router(updates.router)
router.include_router(downloads.router)
logger.info("挂载对客面路由，意图=统一 contract_v1 API 前缀")


def main() -> None:
    """演示对客面路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
