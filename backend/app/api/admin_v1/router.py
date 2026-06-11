"""管理面路由汇总。"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from app.api.admin_v1 import audits, auth, customers, health, instances, licenses, products, versions


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/api/v1", tags=["admin_v1"])
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(products.router)
router.include_router(customers.router)
router.include_router(instances.router)
router.include_router(licenses.router)
router.include_router(versions.router)
router.include_router(audits.router)
logger.info("挂载管理面路由，意图=统一 admin_v1 API 前缀")


def main() -> None:
    """演示管理面路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
