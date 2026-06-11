"""管理面 License 接口。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_v1.schemas import LicenseIssueRequest, MachineCodeParseRequest, OfflineIssueRequest, RevokeLicenseRequest
from app.api.middleware.request_context import get_request_id_from_request
from app.dependencies import current_admin
from app.infrastructure.database.models import Customer, Instance, License, Product
from app.infrastructure.database.session import get_db
from app.services.admin_auth_service import AdminPrincipal
from app.services.audit_service import AuditContext
from app.services.license_service import IssueLicenseCommand, LicenseService, OfflineIssueLicenseCommand
from app.services.machine_code_service import MachineCodeService


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/licenses", tags=["admin_v1"])


def isoformat_utc(value: datetime | None) -> str | None:
    """格式化 UTC 时间文本。"""

    if value is None:
        return None
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def context_from_request(request: Request, principal: AdminPrincipal) -> AuditContext:
    """从请求生成审计上下文。"""

    logger.info("生成 License API 审计上下文，意图=关联 request_id 与管理员")
    return AuditContext(request_id=get_request_id_from_request(request), operator=principal.username, ip=request.client.host if request.client else None)


def admin_response(request: Request, data: Any = None, message: str = "") -> dict[str, Any]:
    """生成管理面统一响应。"""

    return {"success": True, "data": data, "message": message, "requestId": get_request_id_from_request(request)}


async def license_body(license_row: License, db: AsyncSession, service: LicenseService | None = None) -> dict[str, Any]:
    """转换 License ORM 为管理面 camelCase 响应。"""

    logger.info("转换 License 响应体，意图=输出 UI 约定字段")
    state = service.compute_state(license_row, datetime.now(UTC)).value if service is not None else license_row.state
    customer = await db.get(Customer, license_row.customer_id)
    instance = await db.get(Instance, license_row.instance_id)
    product = await db.get(Product, license_row.product_id)
    owner = await db.get(Customer, license_row.owner_customer_id) if license_row.owner_customer_id else None
    return {
        "id": license_row.id,
        "licenseId": license_row.id,
        "customerId": license_row.customer_id,
        "customerName": customer.name if customer is not None else license_row.customer_id,
        "ownerCustomerId": license_row.owner_customer_id,
        "ownerCustomerName": owner.name if owner is not None else None,
        "customerProductBindingId": license_row.customer_product_binding_id,
        "productId": license_row.product_id,
        "productCode": product.code if product is not None else license_row.product_id,
        "productName": product.name if product is not None else license_row.product_id,
        "instanceId": license_row.instance_id,
        "instanceName": instance.name if instance is not None else license_row.instance_id,
        "edition": license_row.edition,
        "issuedAt": isoformat_utc(license_row.issued_at),
        "expiresAt": isoformat_utc(license_row.expires_at),
        "maxUsers": license_row.max_users,
        "features": list(license_row.features),
        "machineFingerprintHash": license_row.machine_fingerprint_hash,
        "fingerprintSchemaVersion": license_row.fingerprint_schema_version,
        "leaseRequired": license_row.lease_required,
        "leaseIntervalHours": license_row.lease_interval_hours,
        "gracePeriodHours": license_row.grace_period_hours,
        "degradationPolicy": dict(license_row.degradation_policy),
        "state": state,
        "revokedAt": isoformat_utc(license_row.revoked_at),
        "revokeReason": license_row.revoke_reason,
        "keyId": license_row.key_id,
    }


@router.get("")
async def list_licenses(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
    customer_id: str | None = None,
    product_id: str | None = None,
    owner_customer_id: str | None = None,
    instance_id: str | None = None,
    state: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """License 列表。"""

    logger.info("调用 License 列表 API，意图=分页筛选授权记录", extra={"username": principal.username})
    statement = select(License)
    if customer_id is not None:
        statement = statement.where(License.customer_id == customer_id)
    if product_id is not None:
        statement = statement.where(License.product_id == product_id)
    if owner_customer_id is not None:
        statement = statement.where(License.owner_customer_id == owner_customer_id)
    if instance_id is not None:
        statement = statement.where(License.instance_id == instance_id)
    if state is not None:
        statement = statement.where(License.state == state)
    count_statement = select(func.count()).select_from(statement.order_by(None).subquery())
    rows = (await db.scalars(statement.order_by(License.created_at.desc()).limit(limit).offset(offset))).all()
    total = int(await db.scalar(count_statement) or 0)
    service = LicenseService(db)
    return admin_response(request, {"items": [await license_body(row, db, service) for row in rows], "total": total, "page": offset // limit + 1, "pageSize": limit})


@router.get("/{license_id}")
async def get_license(
    license_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """License 详情。"""

    logger.info("调用 License 详情 API，意图=读取签发记录", extra={"username": principal.username})
    service = LicenseService(db)
    license_row = await service.repository.get(license_id)
    if license_row is None:
        from app.core.exceptions import ResourceNotFoundError

        raise ResourceNotFoundError(message="License 不存在")
    return admin_response(request, await license_body(license_row, db, service))


@router.post("/issue")
async def issue_license(
    payload: LicenseIssueRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """在线签发 License。"""

    service = LicenseService(db)
    result = await service.issue(
        IssueLicenseCommand(
            customer_id=payload.customer_id,
            product_id=payload.product_id,
            instance_id=payload.instance_id,
            edition=payload.edition,
            expires_at=payload.expires_at,
            max_users=payload.max_users,
            features=payload.features,
            machine_fingerprint_hash=payload.machine_fingerprint_hash,
            fingerprint_schema_version=payload.fingerprint_schema_version,
            factor_hashes=payload.factor_hashes,
            lease_required=payload.lease_required,
            lease_interval_hours=payload.lease_interval_hours,
            grace_period_hours=payload.grace_period_hours,
            degradation_policy=payload.degradation_policy,
        ),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, {"license": await license_body(result.license, db, service), "signedPayload": result.signed_payload}, "License 已签发")


@router.post("/machine-code/parse")
async def parse_machine_code(
    payload: MachineCodeParseRequest,
    request: Request,
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """解析机器码。"""

    logger.info("调用机器码解析 API，意图=为离线签发提供结构化输入", extra={"username": principal.username})
    machine_code = MachineCodeService().parse(payload.machine_code)
    return admin_response(request, machine_code.to_dict())


@router.post("/offline-issue")
async def offline_issue_license(
    payload: OfflineIssueRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """离线签发 License。"""

    service = LicenseService(db)
    result = await service.offline_issue(
        OfflineIssueLicenseCommand(
            machine_code=payload.machine_code,
            edition=payload.edition,
            expires_at=payload.expires_at,
            max_users=payload.max_users,
            features=payload.features,
            grace_period_hours=payload.grace_period_hours,
            degradation_policy=payload.degradation_policy,
        ),
        context=context_from_request(request, principal),
    )
    await db.commit()
    return admin_response(request, {"license": await license_body(result.license, db, service), "signedPayload": result.signed_payload}, "离线 License 已签发")


@router.post("/{license_id}/revoke")
async def revoke_license(
    license_id: str,
    payload: RevokeLicenseRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """吊销 License。"""

    service = LicenseService(db)
    result = await service.revoke(license_id, payload.reason, context=context_from_request(request, principal))
    await db.commit()
    return admin_response(request, {"license": await license_body(result.license, db, service), "revokedTokenCount": result.revoked_token_count}, "License 已吊销")


@router.get("/{license_id}/download")
async def download_license(
    license_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    principal: Annotated[AdminPrincipal, Depends(current_admin)],
) -> dict[str, Any]:
    """下载签名 License 载荷。"""

    logger.info("调用 License 下载 API，意图=读取已签名载荷不重新签名", extra={"username": principal.username})
    payload = await LicenseService(db).get_download_payload(license_id)
    return admin_response(request, {"licenseId": license_id, "signedPayload": payload})


def main() -> None:
    """演示 License 路由数量。"""

    logging.basicConfig(level=logging.INFO)
    print(len(router.routes))


if __name__ == "__main__":
    main()
