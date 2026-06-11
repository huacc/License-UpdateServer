"""对客面升级包下载接口。"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contract_v1.context import audit_context_from_request
from app.infrastructure.database.session import get_db
from app.services.download_service import DownloadService


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/updates", tags=["contract_v1"])


@router.get("/download")
async def download_package(
    token: Annotated[str, Query(min_length=1)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FileResponse:
    """使用一次性 download_token 下载升级包。"""

    logger.info("调用升级包下载 API，意图=消费一次性令牌并流式返回升级包")
    context = audit_context_from_request(request, params_digest="endpoint=updates.download; credential=download_token")
    response = await DownloadService(db).stream_package(token, context=context)
    await db.commit()
    return response


def main() -> None:
    """演示下载路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
