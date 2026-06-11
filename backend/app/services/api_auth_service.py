"""对客凭据校验与防重放服务。

本服务落实 P4.2 与 P4.3：
- activation_code / instance_token / download_token 均只比 SHA-256 哈希。
- request_time 使用配置的新鲜度窗口校验。
- `(instance_id, nonce)` 通过数据库唯一约束去重。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ActivationCodeInvalidError, InstanceTokenInvalidError, OpsError, RequestTimeSkewError, UpgradeUnauthorizedError
from app.infrastructure.database.models import ActivationCode, DownloadToken, InstanceToken, RequestNonce
from app.infrastructure.repositories.activation_code_repository import ActivationCodeRepository
from app.infrastructure.repositories.download_token_repository import DownloadTokenRepository
from app.infrastructure.repositories.instance_token_repository import InstanceTokenRepository
from app.infrastructure.repositories.request_nonce_repository import RequestNonceRepository
from app.modules.security.api_auth import credential_hash, extract_bearer_token, generate_opaque_token
from app.services.audit_service import AuditAction, AuditContext, AuditService
from app.settings import Settings, settings


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InstanceCredential:
    """通过校验的实例凭据上下文。"""

    token_hash: str
    instance_id: str
    license_id: str
    status: str


def utc_now() -> datetime:
    """返回 UTC 当前时间。"""

    logger.info("读取 UTC 当前时间，意图=统一对客凭据过期与防重放校验")
    return datetime.now(UTC)


def normalize_datetime(value: datetime) -> datetime:
    """把数据库或请求时间统一为 UTC aware datetime。"""

    logger.info("规范化时间，意图=兼容 SQLite naive datetime 与 RFC3339 UTC")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def parse_request_time(value: datetime | str) -> datetime:
    """解析 request_time。"""

    logger.info("解析 request_time，意图=执行契约新鲜度窗口校验")
    if isinstance(value, datetime):
        return normalize_datetime(value)
    normalized = value.replace("Z", "+00:00")
    try:
        return normalize_datetime(datetime.fromisoformat(normalized))
    except ValueError as exc:
        raise RequestTimeSkewError(message="request_time 格式错误") from exc


def _api_audit_context(context: AuditContext | None, params_digest: str | None = None) -> AuditContext:
    """生成对客鉴权失败审计上下文。

    若调用方已经传入请求上下文，则保留 request_id、IP 和操作者；若没有传入，则生成
    `api` 来源的兜底上下文，避免后台单测或服务层直接调用时审计缺少链路 ID。
    """

    logger.info("生成对客鉴权失败审计上下文，意图=统一 api.auth_failed 操作者和参数摘要")
    if context is None:
        return AuditContext(request_id=f"req_{uuid4().hex}", operator="api", params_digest=params_digest)
    if params_digest is not None and context.params_digest is None:
        return replace(context, params_digest=params_digest)
    return context


def _credential_digest(credential_type: str, *, instance_id: str | None = None, license_id: str | None = None) -> str:
    """生成脱敏凭据摘要。

    只记录凭据类型和可追溯对象，不记录任何凭据明文或哈希全文。
    """

    logger.info("生成脱敏凭据摘要，意图=审计认证失败但不泄露凭据材料")
    parts = [f"credential={credential_type}"]
    if instance_id is not None:
        parts.append(f"instance_id={instance_id}")
    if license_id is not None:
        parts.append(f"license_id={license_id}")
    return "; ".join(parts)


class ApiAuthService:
    """对客凭据与防重放服务。"""

    def __init__(self, session: AsyncSession, settings_obj: Settings = settings) -> None:
        """初始化对客鉴权服务。"""

        logger.info("初始化对客鉴权服务，意图=绑定凭据仓储与防重放配置")
        self.session = session
        self.settings = settings_obj
        self.activation_code_repository = ActivationCodeRepository(session)
        self.instance_token_repository = InstanceTokenRepository(session)
        self.download_token_repository = DownloadTokenRepository(session)
        self.request_nonce_repository = RequestNonceRepository(session)

    async def verify_activation_code(
        self,
        activation_code: str,
        *,
        instance_id: str | None = None,
        context: AuditContext | None = None,
    ) -> ActivationCode:
        """校验 activation_code 是否存在且未使用。"""

        logger.info("校验 activation_code，意图=激活前只使用授权码哈希查库")
        try:
            record = await self.activation_code_repository.get_by_code_hash(credential_hash(activation_code))
            if record is None or record.status != "unused":
                raise ActivationCodeInvalidError()
            if instance_id is not None and record.instance_id is not None and record.instance_id != instance_id:
                raise ActivationCodeInvalidError(message="授权码与实例不匹配")
            return record
        except OpsError as exc:
            await self._record_auth_failure(
                context=context,
                instance_id=instance_id,
                failure_reason=exc.error_code,
                params_digest=_credential_digest("activation_code", instance_id=instance_id),
            )
            raise

    async def consume_activation_code(
        self,
        activation_code: str,
        *,
        instance_id: str | None = None,
        context: AuditContext | None = None,
    ) -> ActivationCode:
        """原子消费 activation_code，并返回消费后的授权码记录。"""

        logger.info("消费 activation_code，意图=激活流程中以 CAS 保证仅一次成功")
        try:
            code_hash = credential_hash(activation_code)
            affected = await self.activation_code_repository.consume_unused(code_hash, used_at=utc_now())
            if affected != 1:
                raise ActivationCodeInvalidError()
            record = await self.activation_code_repository.get_by_code_hash(code_hash)
            if record is None:
                raise ActivationCodeInvalidError()
            return record
        except OpsError as exc:
            await self._record_auth_failure(
                context=context,
                instance_id=instance_id,
                failure_reason=exc.error_code,
                params_digest=_credential_digest("activation_code", instance_id=instance_id),
            )
            raise

    async def verify_instance_token(
        self,
        token: str,
        *,
        expected_instance_id: str | None = None,
        expected_license_id: str | None = None,
        context: AuditContext | None = None,
    ) -> InstanceCredential:
        """校验 instance_token 明文。"""

        logger.info("校验实例 Bearer 凭据，意图=续租、检查更新、下载授权统一验证实例身份")
        try:
            token_hash = credential_hash(token)
            record = await self.instance_token_repository.get_by_token_hash(token_hash)
            self._assert_instance_token_valid(record, expected_instance_id=expected_instance_id, expected_license_id=expected_license_id)
            assert record is not None
            return InstanceCredential(
                token_hash=record.token_hash,
                instance_id=record.instance_id,
                license_id=record.license_id,
                status=record.status,
            )
        except OpsError as exc:
            await self._record_auth_failure(
                context=context,
                instance_id=expected_instance_id,
                license_id=expected_license_id,
                failure_reason=exc.error_code,
                params_digest=_credential_digest(
                    "instance_token",
                    instance_id=expected_instance_id,
                    license_id=expected_license_id,
                ),
            )
            raise

    async def verify_instance_token_from_authorization(
        self,
        authorization: str | None,
        *,
        expected_instance_id: str | None = None,
        expected_license_id: str | None = None,
        context: AuditContext | None = None,
    ) -> InstanceCredential:
        """从 Authorization 头提取并校验 instance_token。"""

        logger.info("从 Authorization 校验实例凭据，意图=为 FastAPI 依赖提供统一入口")
        try:
            token = extract_bearer_token(authorization)
        except OpsError as exc:
            await self._record_auth_failure(
                context=context,
                instance_id=expected_instance_id,
                license_id=expected_license_id,
                failure_reason=exc.error_code,
                params_digest=_credential_digest(
                    "instance_token",
                    instance_id=expected_instance_id,
                    license_id=expected_license_id,
                ),
            )
            raise
        return await self.verify_instance_token(
            token,
            expected_instance_id=expected_instance_id,
            expected_license_id=expected_license_id,
            context=context,
        )

    async def issue_instance_token(self, *, instance_id: str, license_id: str) -> str:
        """签发新的 instance_token 明文并只保存哈希。"""

        logger.info("签发实例令牌，意图=激活成功时一次性下发明文并只保存哈希", extra={"instance_id": instance_id})
        plaintext_token = generate_opaque_token(32)
        await self.instance_token_repository.add_active_token(
            token_hash=credential_hash(plaintext_token),
            instance_id=instance_id,
            license_id=license_id,
            issued_at=utc_now(),
        )
        return plaintext_token

    async def rotate_instance_token(
        self,
        *,
        current_token_hash: str,
        instance_id: str,
        license_id: str,
        context: AuditContext | None = None,
    ) -> str:
        """轮换 instance_token，旧 token 进入 grace，新 token active。"""

        logger.info("轮换实例令牌，意图=续租时可选下发 next_instance_token", extra={"instance_id": instance_id})
        current_record = await self.instance_token_repository.get_by_token_hash(current_token_hash)
        self._assert_instance_token_valid(current_record, expected_instance_id=instance_id, expected_license_id=license_id)
        grace_expires_at = utc_now() + timedelta(seconds=self.settings.instance_token_grace_seconds)
        await self.instance_token_repository.mark_grace(current_token_hash, expires_at=grace_expires_at)
        plaintext_token = generate_opaque_token(32)
        await self.instance_token_repository.add_active_token(
            token_hash=credential_hash(plaintext_token),
            instance_id=instance_id,
            license_id=license_id,
            issued_at=utc_now(),
            rotated_from=current_token_hash,
        )
        await AuditService(self.session).record(
            AuditAction.LICENSE_TOKEN_ROTATE,
            context=context,
            instance_id=instance_id,
            license_id=license_id,
        )
        return plaintext_token

    async def maybe_rotate_instance_token(
        self,
        *,
        should_rotate: bool,
        current_token_hash: str,
        instance_id: str,
        license_id: str,
        context: AuditContext | None = None,
    ) -> str | None:
        """按开关决定是否轮换 instance_token。"""

        logger.info("判断是否轮换实例令牌，意图=让 LeaseService 可选下发 next_instance_token")
        if not should_rotate:
            return None
        return await self.rotate_instance_token(
            current_token_hash=current_token_hash,
            instance_id=instance_id,
            license_id=license_id,
            context=context,
        )

    async def revoke_instance_tokens(self, instance_id: str, *, revoked_at: datetime | None = None) -> int:
        """吊销实例全部 instance_token。"""

        logger.info("吊销实例令牌，意图=实例或 License 吊销后使旧 Bearer 立即失效", extra={"instance_id": instance_id})
        return await self.instance_token_repository.revoke_for_instance(instance_id, revoked_at=revoked_at or utc_now())

    async def reset_activation_code(
        self,
        activation_code: str,
        *,
        instance_id: str,
        context: AuditContext | None = None,
    ) -> ActivationCode:
        """重置授权码并吊销旧 token，供 LCS 重新激活换发新 token。"""

        logger.info("重置授权码，意图=凭授权码重新激活换取新实例凭据", extra={"instance_id": instance_id})
        code_hash = credential_hash(activation_code)
        record = await self.activation_code_repository.reset_for_reactivation(code_hash, instance_id=instance_id, reset_at=utc_now())
        if record is None:
            raise ActivationCodeInvalidError()
        await self.revoke_instance_tokens(instance_id)
        await AuditService(self.session).record(
            AuditAction.LICENSE_TOKEN_RESET,
            context=context,
            customer_id=record.customer_id,
            instance_id=instance_id,
        )
        return record

    async def verify_download_token(
        self,
        download_token: str,
        *,
        expected_instance_id: str | None = None,
        context: AuditContext | None = None,
    ) -> DownloadToken:
        """校验一次性下载令牌。"""

        logger.info("校验下载令牌，意图=下载端点只使用令牌哈希、过期和绑定状态放行")
        record: DownloadToken | None = None
        try:
            record = await self.download_token_repository.get_by_token_hash(credential_hash(download_token))
            if record is None or record.used:
                raise UpgradeUnauthorizedError(message="下载授权无效或已使用")
            if normalize_datetime(record.expires_at) <= utc_now():
                raise UpgradeUnauthorizedError(message="下载授权已过期")
            if expected_instance_id is not None and record.instance_id != expected_instance_id:
                raise UpgradeUnauthorizedError(message="下载授权与实例不匹配")
            return record
        except OpsError as exc:
            await self._record_auth_failure(
                context=context,
                instance_id=record.instance_id if record is not None else expected_instance_id,
                version_id=record.version_id if record is not None else None,
                failure_reason=exc.error_code,
                params_digest=_credential_digest("download_token", instance_id=expected_instance_id),
            )
            raise

    async def assert_fresh(
        self,
        instance_id: str,
        nonce: str,
        request_time: datetime | str,
        *,
        context: AuditContext | None = None,
    ) -> RequestNonce:
        """校验请求新鲜度并记忆 nonce。"""

        logger.info("校验请求新鲜度与 nonce，意图=防止请求重放", extra={"instance_id": instance_id})
        try:
            now = utc_now()
            parsed_request_time = parse_request_time(request_time)
            window = timedelta(seconds=self.settings.nonce_freshness_window_seconds)
            if abs(now - parsed_request_time) > window:
                raise RequestTimeSkewError()

            cutoff = now - window
            await self.request_nonce_repository.cleanup_before(cutoff)
            return await self.request_nonce_repository.remember_once(instance_id=instance_id, nonce=nonce, seen_at=now)
        except OpsError as exc:
            await self._record_auth_failure(
                context=context,
                instance_id=instance_id,
                failure_reason=exc.error_code,
                params_digest=f"credential=nonce; instance_id={instance_id}; nonce_present={bool(nonce)}",
            )
            raise

    async def _record_auth_failure(
        self,
        *,
        context: AuditContext | None,
        failure_reason: str,
        instance_id: str | None = None,
        license_id: str | None = None,
        version_id: str | None = None,
        params_digest: str | None = None,
    ) -> None:
        """记录对客凭据或防重放失败审计。

        核心逻辑：认证失败必须进入 append-only 审计表，但只记录凭据类型和关联对象，
        不记录授权码、instance_token、download_token 或完整 nonce 明文。
        """

        logger.info(
            "写入对客鉴权失败审计，意图=让伪造凭据、过期凭据和重放请求可追溯",
            extra={"instance_id": instance_id, "failure_reason": failure_reason},
        )
        await AuditService(self.session).record_security_failure(
            AuditAction.API_AUTH_FAILED,
            context=_api_audit_context(context, params_digest),
            instance_id=instance_id,
            license_id=license_id,
            version_id=version_id,
            failure_reason=failure_reason,
        )

    def _assert_instance_token_valid(
        self,
        record: InstanceToken | None,
        *,
        expected_instance_id: str | None,
        expected_license_id: str | None,
    ) -> None:
        """校验实例凭据记录状态、宽限期和绑定关系。"""

        logger.info("校验实例凭据记录，意图=统一映射无效凭据为 LIC-1008")
        if record is None:
            raise InstanceTokenInvalidError()
        if record.status not in {"active", "grace"}:
            raise InstanceTokenInvalidError()
        if record.status == "grace" and record.expires_at is not None and normalize_datetime(record.expires_at) <= utc_now():
            raise InstanceTokenInvalidError(message="实例凭据宽限期已过")
        if expected_instance_id is not None and record.instance_id != expected_instance_id:
            raise InstanceTokenInvalidError(message="实例凭据与实例不匹配")
        if expected_license_id is not None and record.license_id != expected_license_id:
            raise InstanceTokenInvalidError(message="实例凭据与 License 不匹配")


def main() -> None:
    """演示对客鉴权服务类型。"""

    logging.basicConfig(level=logging.INFO)
    print(ApiAuthService.__name__)


if __name__ == "__main__":
    main()
