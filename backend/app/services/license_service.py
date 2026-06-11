"""License 签发与吊销服务。

本模块落实 P6.3：
- 管理面在线签发：实例/客户护栏 → 组装契约 §3 License → SigningService → 落库 → 审计。
- 离线签发：解析机器码 → 隐私校验 → mode=offline、lease_required=false → 签名落库。
- 吊销：License 置 revoked，关联 instance_token 置 revoked，并写审计。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ContractPayloadInvalidError, ResourceNotFoundError
from app.domain.rules.license_state_rules import LicenseStateInput, compute_license_state
from app.domain.value_objects.degradation_policy import DegradationMode, DegradationPolicy
from app.domain.value_objects.edition import Edition, parse_edition
from app.domain.value_objects.business_scope import DEFAULT_PRODUCT_ID
from app.domain.value_objects.license_state import LicenseState
from app.infrastructure.database.models import License
from app.infrastructure.repositories.customer_repository import CustomerRepository
from app.infrastructure.repositories.instance_token_repository import InstanceTokenRepository
from app.infrastructure.repositories.license_repository import LicenseRepository
from app.modules.machinecode.parser import MachineCode
from app.modules.security.signing import SigningService, create_signing_service
from app.services.api_auth_service import ApiAuthService
from app.services.audit_service import AuditAction, AuditContext, AuditService
from app.services.business_scope_service import BusinessScopeService
from app.services.instance_service import InstanceService
from app.services.lease_service import LeaseService
from app.services.machine_code_service import MachineCodeService


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IssueLicenseCommand:
    """在线签发 License 命令。"""

    customer_id: str
    instance_id: str
    edition: Edition | str
    expires_at: datetime
    max_users: int
    features: list[str]
    product_id: str | None = DEFAULT_PRODUCT_ID
    machine_fingerprint_hash: str | None = None
    fingerprint_schema_version: str = "1"
    factor_hashes: dict[str, str] | None = None
    lease_required: bool = True
    lease_interval_hours: int | None = 168
    grace_period_hours: int = 336
    degradation_policy: DegradationPolicy | dict[str, Any] | None = None


@dataclass(frozen=True)
class OfflineIssueLicenseCommand:
    """离线签发 License 命令。"""

    machine_code: MachineCode | bytes | str | dict[str, Any]
    edition: Edition | str
    expires_at: datetime
    max_users: int
    features: list[str]
    grace_period_hours: int = 336
    degradation_policy: DegradationPolicy | dict[str, Any] | None = None


@dataclass(frozen=True)
class ActivateLicenseCommand:
    """在线激活命令。"""

    activation_code: str
    instance_id: str
    machine_fingerprint_hash: str
    fingerprint_schema_version: str
    factor_hashes: dict[str, str] | None
    platform: str
    app_version: str | None
    nonce: str
    request_time: datetime | str


@dataclass(frozen=True)
class LicenseIssueResult:
    """License 签发结果。"""

    license: License
    signed_payload: dict[str, Any]


@dataclass(frozen=True)
class ActivationResult:
    """在线激活结果。"""

    status: str
    license: License
    signed_payload: dict[str, Any]
    instance_token: str
    lease: object


@dataclass(frozen=True)
class LicenseObjectInput:
    """构造待签名 License 对象所需字段。"""

    license_id: str
    customer_id: str
    customer_name: str
    product_id: str
    product_code: str
    product_name: str
    owner_customer_id: str | None
    customer_product_binding_id: str | None
    instance_id: str
    edition: Edition
    issued_at: datetime
    expires_at: datetime
    max_users: int
    features: list[str]
    machine_fingerprint_hash: str
    fingerprint_schema_version: str
    factor_hashes: dict[str, str] | None
    lease_required: bool
    lease_interval_hours: int | None
    grace_period_hours: int
    degradation_policy: DegradationPolicy


@dataclass(frozen=True)
class RevokeLicenseResult:
    """License 吊销结果。"""

    license: License
    revoked_token_count: int = field(default=0)


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一 License 签发与吊销时间")
    return datetime.now(UTC)


def normalize_datetime(value: datetime) -> datetime:
    """把时间统一为 UTC aware datetime。"""

    logger.info("规范化 License 时间，意图=兼容 SQLite naive datetime")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def isoformat_utc(value: datetime) -> str:
    """输出契约要求的 UTC RFC3339 字符串。"""

    logger.info("格式化 UTC 时间，意图=写入 License signed_payload")
    return normalize_datetime(value).isoformat().replace("+00:00", "Z")


def _ensure_audit_context(context: AuditContext | None) -> AuditContext:
    """确保 License 服务调用有审计上下文。"""

    logger.info("确保 License 服务审计上下文，意图=保证签发与吊销可追溯")
    return context or AuditContext(request_id=f"req_{uuid4().hex}", operator="admin")


def _normalize_policy(
    value: DegradationPolicy | dict[str, Any] | None,
    *,
    fallback_mode: DegradationMode,
) -> DegradationPolicy:
    """规范化降级策略。"""

    logger.info("规范化 License 降级策略，意图=确保签名字段与契约 §3.4 一致")
    if isinstance(value, DegradationPolicy):
        if value.mode != fallback_mode:
            raise ContractPayloadInvalidError(message="degradation_policy.mode 与签发模式不一致")
        return value
    return DegradationPolicy.from_dict(value, fallback_mode=fallback_mode)


def _validate_issue_common(edition: Edition | str, expires_at: datetime, max_users: int, features: list[str]) -> Edition:
    """校验签发命令通用字段。"""

    logger.info("校验 License 签发通用字段，意图=避免无效权益进入签名对象")
    parsed_edition = edition if isinstance(edition, Edition) else parse_edition(str(edition))
    if normalize_datetime(expires_at) <= utc_now():
        raise ContractPayloadInvalidError(message="expires_at 必须晚于当前时间")
    if max_users <= 0:
        raise ContractPayloadInvalidError(message="max_users 必须大于 0")
    if not features or not all(isinstance(item, str) and item for item in features):
        raise ContractPayloadInvalidError(message="features 必须是非空字符串数组")
    return parsed_edition


class LicenseService:
    """License 签发与吊销应用服务。"""

    def __init__(self, session: AsyncSession, signing_service: SigningService | None = None) -> None:
        """初始化 License 服务。"""

        logger.info("初始化 License 服务，意图=绑定仓储、签名服务和审计服务")
        self.session = session
        self.repository = LicenseRepository(session)
        self.customer_repository = CustomerRepository(session)
        self.instance_service = InstanceService(session)
        self.audit_service = AuditService(session)
        self.instance_token_repository = InstanceTokenRepository(session)
        self.api_auth_service = ApiAuthService(session)
        self.machine_code_service = MachineCodeService()
        self.scope_service = BusinessScopeService(session)
        self.signing_service = signing_service or create_signing_service()

    async def issue(self, command: IssueLicenseCommand, *, context: AuditContext | None = None) -> LicenseIssueResult:
        """在线签发 License。"""

        logger.info("在线签发 License，意图=生成可验签授权文件并落库", extra={"instance_id": command.instance_id})
        ctx = _ensure_audit_context(context)
        edition = _validate_issue_common(command.edition, command.expires_at, command.max_users, command.features)
        instance = await self.instance_service.assert_active(command.instance_id, context=ctx, guarded_action=AuditAction.LICENSE_ISSUE)
        if instance.customer_id != command.customer_id:
            await self.audit_service.record_failure(
                AuditAction.LICENSE_ISSUE,
                context=ctx,
                customer_id=command.customer_id,
                instance_id=command.instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="实例不属于指定客户")
        customer = await self.customer_repository.get(command.customer_id)
        if customer is None:
            await self.audit_service.record_failure(
                AuditAction.LICENSE_ISSUE,
                context=ctx,
                customer_id=command.customer_id,
                instance_id=command.instance_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="客户不存在")
        requested_product_id = command.product_id or instance.product_id
        if requested_product_id != instance.product_id:
            await self.audit_service.record_failure(
                AuditAction.LICENSE_ISSUE,
                context=ctx,
                customer_id=command.customer_id,
                instance_id=command.instance_id,
                failure_reason=ContractPayloadInvalidError.default_definition.error_code,
            )
            raise ContractPayloadInvalidError(message="签发产品必须与实例绑定产品一致")
        scope = await self.scope_service.ensure_customer_product_binding(instance.product_id, customer.id)

        machine_fingerprint_hash = command.machine_fingerprint_hash or instance.machine_fingerprint_hash
        if machine_fingerprint_hash is None:
            await self.audit_service.record_failure(
                AuditAction.LICENSE_ISSUE,
                context=ctx,
                customer_id=command.customer_id,
                instance_id=command.instance_id,
                failure_reason=ContractPayloadInvalidError.default_definition.error_code,
            )
            raise ContractPayloadInvalidError(message="实例未绑定机器指纹，不能在线签发")
        await self.instance_service.assert_fingerprint(
            command.instance_id,
            machine_fingerprint_hash,
            context=ctx,
            guarded_action=AuditAction.LICENSE_ISSUE,
        )

        policy = _normalize_policy(command.degradation_policy, fallback_mode=DegradationMode.ONLINE)
        result = await self._persist_signed_license(
            LicenseObjectInput(
                license_id=f"lic_{uuid4().hex[:24]}",
                customer_id=customer.id,
                customer_name=customer.name,
                product_id=scope.product.id,
                product_code=scope.product.code,
                product_name=scope.product.name,
                owner_customer_id=scope.owner_customer.id if scope.owner_customer is not None else None,
                customer_product_binding_id=scope.binding.id,
                instance_id=instance.id,
                edition=edition,
                issued_at=utc_now(),
                expires_at=normalize_datetime(command.expires_at),
                max_users=command.max_users,
                features=list(command.features),
                machine_fingerprint_hash=machine_fingerprint_hash,
                fingerprint_schema_version=command.fingerprint_schema_version,
                factor_hashes=command.factor_hashes,
                lease_required=command.lease_required,
                lease_interval_hours=command.lease_interval_hours,
                grace_period_hours=command.grace_period_hours,
                degradation_policy=policy,
            ),
            context=ctx,
            action=AuditAction.LICENSE_ISSUE,
        )
        return result

    async def activate(self, command: ActivateLicenseCommand, *, context: AuditContext | None = None) -> ActivationResult:
        """对客在线激活，并一次性下发 instance_token。"""

        logger.info("在线激活 License，意图=消费授权码、签发 License、创建首租约并下发实例凭据", extra={"instance_id": command.instance_id})
        ctx = _ensure_audit_context(context)
        await self.api_auth_service.assert_fresh(command.instance_id, command.nonce, command.request_time, context=ctx)
        activation_code = await self.api_auth_service.verify_activation_code(
            command.activation_code,
            instance_id=command.instance_id,
            context=ctx,
        )
        instance = await self.instance_service.assert_active(
            command.instance_id,
            context=ctx,
            guarded_action=AuditAction.LICENSE_ACTIVATE,
        )
        if instance.customer_id != activation_code.customer_id:
            await self.audit_service.record_failure(
                AuditAction.LICENSE_ACTIVATE,
                context=ctx,
                customer_id=activation_code.customer_id,
                instance_id=command.instance_id,
                failure_reason=ContractPayloadInvalidError.default_definition.error_code,
            )
            raise ContractPayloadInvalidError(message="授权码客户与实例客户不一致")
        if activation_code.product_id != instance.product_id:
            await self.audit_service.record_failure(
                AuditAction.LICENSE_ACTIVATE,
                context=ctx,
                customer_id=activation_code.customer_id,
                instance_id=command.instance_id,
                failure_reason=ContractPayloadInvalidError.default_definition.error_code,
            )
            raise ContractPayloadInvalidError(message="授权码产品与实例产品不一致")
        await self.instance_service.assert_fingerprint(
            command.instance_id,
            command.machine_fingerprint_hash,
            context=ctx,
            guarded_action=AuditAction.LICENSE_ACTIVATE,
            bind_if_missing=True,
        )
        consumed_code = await self.api_auth_service.consume_activation_code(
            command.activation_code,
            instance_id=command.instance_id,
            context=ctx,
        )
        customer = await self.customer_repository.get(consumed_code.customer_id)
        if customer is None:
            raise ResourceNotFoundError(message="客户不存在")
        scope = await self.scope_service.ensure_customer_product_binding(instance.product_id, customer.id)

        issued_at = utc_now()
        policy = DegradationPolicy.online_default()
        issue_result = await self._persist_signed_license(
            LicenseObjectInput(
                license_id=f"lic_{uuid4().hex[:24]}",
                customer_id=customer.id,
                customer_name=customer.name,
                product_id=scope.product.id,
                product_code=scope.product.code,
                product_name=scope.product.name,
                owner_customer_id=scope.owner_customer.id if scope.owner_customer is not None else None,
                customer_product_binding_id=scope.binding.id,
                instance_id=command.instance_id,
                edition=parse_edition(consumed_code.edition),
                issued_at=issued_at,
                expires_at=issued_at + timedelta(days=consumed_code.validity_days),
                max_users=consumed_code.max_users,
                features=list(consumed_code.features),
                machine_fingerprint_hash=command.machine_fingerprint_hash,
                fingerprint_schema_version=command.fingerprint_schema_version,
                factor_hashes=dict(command.factor_hashes) if command.factor_hashes is not None else None,
                lease_required=True,
                lease_interval_hours=168,
                grace_period_hours=336,
                degradation_policy=policy,
            ),
            context=ctx,
            action=AuditAction.LICENSE_ACTIVATE,
        )
        lease = await LeaseService(self.session).open_first_lease(issue_result.license.id, command.instance_id, issued_at)
        instance_token = await self.api_auth_service.issue_instance_token(
            instance_id=command.instance_id,
            license_id=issue_result.license.id,
        )
        return ActivationResult(
            status="activated",
            license=issue_result.license,
            signed_payload=issue_result.signed_payload,
            instance_token=instance_token,
            lease=lease,
        )

    async def offline_issue(
        self,
        command: OfflineIssueLicenseCommand,
        *,
        context: AuditContext | None = None,
    ) -> LicenseIssueResult:
        """基于机器码离线签发 License。"""

        logger.info("离线签发 License，意图=基于机器码生成无需在线续租的授权文件")
        ctx = _ensure_audit_context(context)
        edition = _validate_issue_common(command.edition, command.expires_at, command.max_users, command.features)
        machine_code = command.machine_code if isinstance(command.machine_code, MachineCode) else self.machine_code_service.parse(command.machine_code)
        instance = await self.instance_service.assert_active(
            machine_code.instance_id,
            context=ctx,
            guarded_action=AuditAction.LICENSE_OFFLINE_ISSUE,
        )
        await self.instance_service.assert_fingerprint(
            instance.id,
            machine_code.machine_fingerprint_hash,
            context=ctx,
            guarded_action=AuditAction.LICENSE_OFFLINE_ISSUE,
            bind_if_missing=True,
        )
        customer = await self.customer_repository.get(instance.customer_id)
        if customer is None:
            await self.audit_service.record_failure(
                AuditAction.LICENSE_OFFLINE_ISSUE,
                context=ctx,
                customer_id=instance.customer_id,
                instance_id=instance.id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="客户不存在")
        scope = await self.scope_service.ensure_customer_product_binding(instance.product_id, customer.id)

        policy = _normalize_policy(command.degradation_policy, fallback_mode=DegradationMode.OFFLINE)
        return await self._persist_signed_license(
            LicenseObjectInput(
                license_id=f"lic_{uuid4().hex[:24]}",
                customer_id=customer.id,
                customer_name=customer.name,
                product_id=scope.product.id,
                product_code=scope.product.code,
                product_name=scope.product.name,
                owner_customer_id=scope.owner_customer.id if scope.owner_customer is not None else None,
                customer_product_binding_id=scope.binding.id,
                instance_id=instance.id,
                edition=edition,
                issued_at=utc_now(),
                expires_at=normalize_datetime(command.expires_at),
                max_users=command.max_users,
                features=list(command.features),
                machine_fingerprint_hash=machine_code.machine_fingerprint_hash,
                fingerprint_schema_version=machine_code.fingerprint_schema_version,
                factor_hashes=dict(machine_code.factor_hashes),
                lease_required=False,
                lease_interval_hours=None,
                grace_period_hours=command.grace_period_hours,
                degradation_policy=policy,
            ),
            context=ctx,
            action=AuditAction.LICENSE_OFFLINE_ISSUE,
        )

    async def revoke(self, license_id: str, reason: str, *, context: AuditContext | None = None) -> RevokeLicenseResult:
        """吊销 License 并吊销关联实例凭据。"""

        logger.info("吊销 License，意图=阻断后续续租并使旧实例凭据失效", extra={"license_id": license_id})
        ctx = _ensure_audit_context(context)
        license_row = await self.repository.get(license_id)
        if license_row is None:
            await self.audit_service.record_failure(
                AuditAction.LICENSE_REVOKE,
                context=ctx,
                license_id=license_id,
                failure_reason=ResourceNotFoundError.default_definition.error_code,
            )
            raise ResourceNotFoundError(message="License 不存在")
        revoked_at = utc_now()
        revoked = await self.repository.revoke(license_row, revoked_at=revoked_at, reason=reason)
        revoked_token_count = await self.instance_token_repository.revoke_for_instance(revoked.instance_id, revoked_at=revoked_at)
        await self.audit_service.record(
            AuditAction.LICENSE_REVOKE,
            context=ctx,
            customer_id=revoked.customer_id,
            instance_id=revoked.instance_id,
            license_id=revoked.id,
        )
        return RevokeLicenseResult(license=revoked, revoked_token_count=revoked_token_count)

    def compute_state(self, license_row: License, now: datetime) -> LicenseState:
        """调用 P6.1 状态规则计算 License 权威状态。"""

        logger.info("计算 License 权威状态，意图=让管理面和对客面复用同一状态机", extra={"license_id": license_row.id})
        return compute_license_state(
            LicenseStateInput(
                issued_at=license_row.issued_at,
                expires_at=license_row.expires_at,
                state=license_row.state,
                revoked_at=license_row.revoked_at,
                degradation_policy=DegradationPolicy.from_dict(license_row.degradation_policy),
            ),
            now,
        )

    def build_license_object(self, value: LicenseObjectInput) -> dict[str, Any]:
        """组装契约 §3 的未签名 License 对象。"""

        logger.info("组装未签名 License 对象，意图=集中保证 signed_payload 字段与契约一致")
        payload: dict[str, Any] = {
            "contract_version": "v1",
            "license_id": value.license_id,
            "customer_id": value.customer_id,
            "customer_name": value.customer_name,
            "product_id": value.product_id,
            "product_code": value.product_code,
            "product_name": value.product_name,
            "instance_id": value.instance_id,
            "edition": value.edition.value,
            "issued_at": isoformat_utc(value.issued_at),
            "expires_at": isoformat_utc(value.expires_at),
            "max_users": value.max_users,
            "features": value.features,
            "machine_fingerprint_hash": value.machine_fingerprint_hash,
            "fingerprint_schema_version": value.fingerprint_schema_version,
            "lease_required": value.lease_required,
            "grace_period_hours": value.grace_period_hours,
            "degradation_policy": value.degradation_policy.to_dict(),
        }
        if value.factor_hashes is not None:
            payload["factor_hashes"] = dict(value.factor_hashes)
        if value.lease_interval_hours is not None:
            payload["lease_interval_hours"] = value.lease_interval_hours
        return payload

    async def get_download_payload(self, license_id: str) -> dict[str, Any]:
        """读取已签名 License 成品。"""

        logger.info("读取 License 下载载荷，意图=重下载不重签", extra={"license_id": license_id})
        license_row = await self.repository.get(license_id)
        if license_row is None:
            raise ResourceNotFoundError(message="License 不存在")
        return dict(license_row.signed_payload)

    async def _persist_signed_license(
        self,
        value: LicenseObjectInput,
        *,
        context: AuditContext,
        action: AuditAction,
    ) -> LicenseIssueResult:
        """签名、落库并记录审计。"""

        logger.info("持久化签名 License，意图=签名成品与服务端索引字段保持一致", extra={"license_id": value.license_id})
        signed_payload = self.signing_service.sign_license(self.build_license_object(value))
        state = compute_license_state(
            LicenseStateInput(
                issued_at=value.issued_at,
                expires_at=value.expires_at,
                degradation_policy=value.degradation_policy,
            ),
            value.issued_at,
        )
        license_row = await self.repository.add(
            License(
                id=value.license_id,
                customer_id=value.customer_id,
                product_id=value.product_id,
                owner_customer_id=value.owner_customer_id,
                customer_product_binding_id=value.customer_product_binding_id,
                instance_id=value.instance_id,
                edition=value.edition.value,
                issued_at=value.issued_at,
                expires_at=value.expires_at,
                max_users=value.max_users,
                features=list(value.features),
                machine_fingerprint_hash=value.machine_fingerprint_hash,
                fingerprint_schema_version=value.fingerprint_schema_version,
                factor_hashes=dict(value.factor_hashes) if value.factor_hashes is not None else None,
                lease_required=value.lease_required,
                lease_interval_hours=value.lease_interval_hours,
                grace_period_hours=value.grace_period_hours,
                degradation_policy=value.degradation_policy.to_dict(),
                state=state.value,
                signed_payload=signed_payload,
                key_id=str(signed_payload["key_id"]),
                created_at=value.issued_at,
            )
        )
        await self.audit_service.record(
            action,
            context=context,
            customer_id=value.customer_id,
            instance_id=value.instance_id,
            license_id=license_row.id,
        )
        return LicenseIssueResult(license=license_row, signed_payload=signed_payload)


def main() -> None:
    """演示 License 服务类型。"""

    logging.basicConfig(level=logging.INFO)
    print(LicenseService.__name__)


if __name__ == "__main__":
    main()
