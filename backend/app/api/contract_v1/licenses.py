"""对客面 License 激活与续租接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contract_v1.context import audit_context_from_request
from app.api.contract_v1.schemas import ActivationRequest, LeaseRenewRequest
from app.infrastructure.database.models import Lease
from app.infrastructure.database.session import get_db
from app.services.lease_service import RenewCommand, LeaseService
from app.services.license_service import ActivateLicenseCommand, LicenseService


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/licenses", tags=["contract_v1"])


def isoformat_utc(value: datetime) -> str:
    """格式化 UTC 时间文本。"""

    logger.info("格式化对客 License 接口时间，意图=输出 contract_v1 RFC3339 字段")
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def lease_body(lease: Lease | None, server_time: datetime, *, include_version: bool) -> dict[str, Any] | None:
    """转换租约 ORM 为契约响应字段。"""

    logger.info("转换租约响应体，意图=保持 lease 字段与契约 §5.3/§5.4 一致")
    if lease is None:
        return None
    data: dict[str, Any] = {
        "lease_id": lease.id,
        "expires_at": isoformat_utc(lease.lease_expires_at),
        "server_time": isoformat_utc(server_time),
    }
    if include_version:
        data["lease_version"] = lease.lease_version
    return data


@router.post("/activations")
async def activate_license(
    payload: ActivationRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """在线激活 License，无需 Bearer。"""

    logger.info("调用在线激活 API，意图=用 activation_code 换取 License、首租约和 instance_token")
    context = audit_context_from_request(request, params_digest=f"endpoint=licenses.activations; instance_id={payload.instance_id}")
    result = await LicenseService(db).activate(
        ActivateLicenseCommand(
            activation_code=payload.activation_code,
            instance_id=payload.instance_id,
            machine_fingerprint_hash=payload.machine_fingerprint_hash,
            fingerprint_schema_version=payload.fingerprint_schema_version,
            factor_hashes=payload.factor_hashes,
            platform=payload.platform,
            app_version=payload.app_version,
            nonce=payload.nonce,
            request_time=payload.request_time,
        ),
        context=context,
    )
    await db.commit()
    return {
        "contract_version": "v1",
        "status": result.status,
        "license": result.signed_payload,
        "instance_token": result.instance_token,
        "lease": lease_body(result.lease, result.lease.server_time, include_version=False),
    }


@router.post("/leases")
async def renew_lease(
    payload: LeaseRenewRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """在线续租，必须携带 Bearer instance_token。"""

    logger.info("调用在线续租 API，意图=刷新租约并可选轮换 instance_token")
    context = audit_context_from_request(
        request,
        params_digest=f"endpoint=licenses.leases; instance_id={payload.instance_id}; license_id={payload.license_id}",
    )
    result = await LeaseService(db).renew(
        RenewCommand(
            authorization=request.headers.get("authorization"),
            instance_id=payload.instance_id,
            license_id=payload.license_id,
            machine_fingerprint_hash=payload.machine_fingerprint_hash,
            nonce=payload.nonce,
            request_time=payload.request_time,
            current_lease_id=payload.current_lease_id,
            app_version=payload.app_version,
            rotate_token=payload.rotate_token,
        ),
        context=context,
    )
    await db.commit()
    return {
        "contract_version": "v1",
        "status": result.status,
        "lease": lease_body(result.lease, result.server_time, include_version=True),
        "next_instance_token": result.next_instance_token,
    }


def main() -> None:
    """演示对客 License 路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
