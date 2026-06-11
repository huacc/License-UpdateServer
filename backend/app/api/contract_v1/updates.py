"""对客面检查更新与下载授权接口。"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contract_v1.context import audit_context_from_request
from app.api.contract_v1.schemas import DownloadGrantRequest, UpdateCheckRequest
from app.infrastructure.database.session import get_db
from app.services.download_service import DownloadGrantCommand, DownloadService
from app.services.update_service import CheckUpdateCommand, UpdateService


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/updates", tags=["contract_v1"])


@router.post("/check")
async def check_updates(
    payload: UpdateCheckRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """检查可升级版本，必须携带 Bearer instance_token。"""

    logger.info("调用检查更新 API，意图=返回最新可升级版本或明确 reason")
    context = audit_context_from_request(request, params_digest=f"endpoint=updates.check; instance_id={payload.instance_id}")
    result = await UpdateService(db).check(
        CheckUpdateCommand(
            authorization=request.headers.get("authorization"),
            instance_id=payload.instance_id,
            current_version=payload.current_version,
            platform=payload.platform,
            license_status_digest=payload.license_status_digest,
            channel=payload.channel,
        ),
        context=context,
    )
    return result.to_contract_body()


@router.post("/download-grant")
async def grant_download(
    payload: DownloadGrantRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """签发一次性下载授权，必须携带 Bearer instance_token。"""

    logger.info("调用下载授权 API，意图=签发限时一次性 download_token")
    context = audit_context_from_request(request, params_digest=f"endpoint=updates.download_grant; instance_id={payload.instance_id}")
    result = await DownloadService(db).grant(
        DownloadGrantCommand(
            authorization=request.headers.get("authorization"),
            instance_id=payload.instance_id,
            version=payload.version,
            license_status_digest=payload.license_status_digest,
            nonce=payload.nonce,
            request_time=payload.request_time,
            platform=payload.platform,
        ),
        context=context,
    )
    await db.commit()
    return result.to_contract_body()


@router.get("/manifest/{version_id}")
async def get_update_manifest(
    version_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """读取已发布升级包的签名 manifest，必须携带 Bearer instance_token。"""

    logger.info("调用对客 manifest API，意图=让 LCS 获取可验签的升级包清单", extra={"version_id": version_id})
    context = audit_context_from_request(request, params_digest=f"endpoint=updates.manifest; version_id={version_id}")
    return await UpdateService(db).get_manifest(
        version_id,
        authorization=request.headers.get("authorization"),
        context=context,
    )


def main() -> None:
    """演示对客更新路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
