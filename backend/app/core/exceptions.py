"""统一异常与错误码映射。

本模块落实 P2.2：
- `OpsError` 是所有可预期业务错误的统一基类。
- 对客错误码严格覆盖后端详设 §7.5.1 与执行计划 P2.2 要求的 OPS 触发子集。
- 管理面错误统一使用 `OPS-xxxx`，避免与契约错误码混用。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from http import HTTPStatus
from typing import ClassVar


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ErrorDefinition:
    """错误码定义。

    `message` 与 `suggested_action` 是面向调用方的默认文案；业务服务后续可以在抛出异常时
    覆盖 `message`，但不应改变错误码语义。
    """

    error_code: str
    message: str
    suggested_action: str
    http_status: int


class OpsError(Exception):
    """MC-OPS 统一异常基类。

    设计意图：
    - API 层只依赖本基类即可完成两个 API 面的错误渲染。
    - 业务层通过明确子类表达错误原因，避免到处散落字符串错误码。
    """

    default_definition: ClassVar[ErrorDefinition] = ErrorDefinition(
        error_code="OPS-0500",
        message="服务器内部错误",
        suggested_action="请稍后重试或联系运维人员",
        http_status=int(HTTPStatus.INTERNAL_SERVER_ERROR),
    )

    def __init__(
        self,
        message: str | None = None,
        *,
        suggested_action: str | None = None,
        http_status: int | None = None,
        error_code: str | None = None,
    ) -> None:
        """创建统一异常实例。"""

        definition = self.default_definition
        self.error_code = error_code or definition.error_code
        self.code = self.error_code
        self.message = message or definition.message
        self.suggested_action = suggested_action or definition.suggested_action
        self.http_status = http_status or definition.http_status
        logger.info("创建 OpsError，意图=携带错误码供 API 层统一渲染", extra={"error_code": self.error_code})
        super().__init__(self.message)

    def to_contract_body(self) -> dict[str, str]:
        """转换为契约 §8 的对客错误响应体。"""

        logger.info("转换对客错误响应体，意图=严格使用 contract_v1 错误格式", extra={"error_code": self.error_code})
        return {
            "contract_version": "v1",
            "error_code": self.error_code,
            "message": self.message,
            "suggested_action": self.suggested_action,
        }

    def to_admin_body(self, request_id: str) -> dict[str, str | bool]:
        """转换为管理面统一错误响应体。"""

        logger.info("转换管理面错误响应体，意图=使用 UI 约定的 camelCase 错误结构", extra={"error_code": self.error_code})
        return {
            "success": False,
            "errorCode": self.error_code,
            "errorMessage": self.message,
            "requestId": request_id,
        }


class ActivationCodeInvalidError(OpsError):
    """授权码无效、已用或与实例不匹配。"""

    default_definition = ErrorDefinition(
        "LIC-1001",
        "授权码无效",
        "请确认授权码是否正确、未使用且与目标实例匹配",
        int(HTTPStatus.BAD_REQUEST),
    )


class MachineFingerprintMismatchError(OpsError):
    """机器指纹与 License 或授权记录不匹配。"""

    default_definition = ErrorDefinition(
        "LIC-1002",
        "机器指纹不匹配",
        "请在管理后台重新核验机器码并重新签发",
        int(HTTPStatus.CONFLICT),
    )


class InstanceDisabledOrLicenseRevokedError(OpsError):
    """实例已停用或 License 已吊销。"""

    default_definition = ErrorDefinition(
        "LIC-1003",
        "实例已停用或 License 已吊销",
        "请联系厂商管理员恢复实例或重新签发 License",
        int(HTTPStatus.FORBIDDEN),
    )


class ContractPayloadInvalidError(OpsError):
    """License、机器码或契约请求体格式错误。"""

    default_definition = ErrorDefinition(
        "LIC-1007",
        "License 或机器码文件格式错误",
        "请检查文件格式、字段完整性与契约版本",
        int(HTTPStatus.BAD_REQUEST),
    )


class InstanceTokenInvalidError(OpsError):
    """实例长期凭据无效或已失效。"""

    default_definition = ErrorDefinition(
        "LIC-1008",
        "实例凭据无效或已失效",
        "请重新激活实例或联系厂商管理员重置凭据",
        int(HTTPStatus.UNAUTHORIZED),
    )


class UpgradeUnauthorizedError(OpsError):
    """升级未授权或下载令牌无效。"""

    default_definition = ErrorDefinition(
        "UPG-2003",
        "未授权升级或无下载授权",
        "请确认 License 权益、版本兼容性或重新申请下载授权",
        int(HTTPStatus.FORBIDDEN),
    )


class VersionIncompatibleError(OpsError):
    """当前版本不在升级包兼容范围内。"""

    default_definition = ErrorDefinition(
        "UPG-2002",
        "版本不兼容",
        "请确认当前版本是否位于升级包声明的可升级范围内",
        int(HTTPStatus.CONFLICT),
    )


class DowngradeRejectedError(OpsError):
    """旧包或降级被拒绝。"""

    default_definition = ErrorDefinition(
        "UPG-2007",
        "旧包或降级被拒绝",
        "请使用更新的升级包，或由厂商显式签发允许回滚的版本",
        int(HTTPStatus.CONFLICT),
    )


class RequestTimeSkewError(OpsError):
    """请求时间超出允许的新鲜度窗口。"""

    default_definition = ErrorDefinition(
        "SVC-3003",
        "请求时间偏移过大",
        "请校准客户端时间后重试",
        int(HTTPStatus.BAD_REQUEST),
    )


class RequestReplayError(OpsError):
    """请求 nonce 在新鲜度窗口内重复。"""

    default_definition = ErrorDefinition(
        "SVC-3004",
        "检测到重放请求",
        "请生成新的 nonce 后重新发起请求",
        int(HTTPStatus.CONFLICT),
    )


class AdminAuthenticationError(OpsError):
    """管理面认证失败。"""

    default_definition = ErrorDefinition(
        "OPS-0401",
        "管理员认证失败",
        "请重新登录后再操作",
        int(HTTPStatus.UNAUTHORIZED),
    )


class AdminPermissionDeniedError(OpsError):
    """管理面权限不足。"""

    default_definition = ErrorDefinition(
        "OPS-0403",
        "无权执行该操作",
        "请确认当前管理员会话是否具备操作权限",
        int(HTTPStatus.FORBIDDEN),
    )


class ResourceNotFoundError(OpsError):
    """管理面资源不存在。"""

    default_definition = ErrorDefinition(
        "OPS-0404",
        "资源不存在",
        "请刷新列表后重试",
        int(HTTPStatus.NOT_FOUND),
    )


class DisabledResourceConflictError(OpsError):
    """停用护栏冲突。"""

    default_definition = ErrorDefinition(
        "OPS-0101",
        "资源已停用，拒绝继续操作",
        "请恢复资源后再执行该操作",
        int(HTTPStatus.CONFLICT),
    )


class VersionArchivedConflictError(OpsError):
    """版本已下架，不能继续发布或授权下载。"""

    default_definition = ErrorDefinition(
        "OPS-0201",
        "版本已下架",
        "请选择可发布版本或重新创建版本",
        int(HTTPStatus.CONFLICT),
    )


class SystemInternalError(OpsError):
    """系统内部错误。"""

    default_definition = ErrorDefinition(
        "OPS-0500",
        "服务器内部错误",
        "请稍后重试或联系运维人员",
        int(HTTPStatus.INTERNAL_SERVER_ERROR),
    )


CONTRACT_ERROR_CLASSES: tuple[type[OpsError], ...] = (
    ActivationCodeInvalidError,
    MachineFingerprintMismatchError,
    InstanceDisabledOrLicenseRevokedError,
    ContractPayloadInvalidError,
    InstanceTokenInvalidError,
    UpgradeUnauthorizedError,
    VersionIncompatibleError,
    DowngradeRejectedError,
    RequestTimeSkewError,
    RequestReplayError,
)
"""P2 计划要求覆盖的对客错误码子集。"""


ADMIN_ERROR_CLASSES: tuple[type[OpsError], ...] = (
    AdminAuthenticationError,
    AdminPermissionDeniedError,
    ResourceNotFoundError,
    DisabledResourceConflictError,
    VersionArchivedConflictError,
    SystemInternalError,
)
"""管理面基础错误码集合。"""


def contract_error_map() -> dict[str, type[OpsError]]:
    """返回对客错误码到异常类的映射。"""

    logger.info("生成对客错误码映射，意图=供测试和业务层校验错误码覆盖完整性")
    return {error.default_definition.error_code: error for error in CONTRACT_ERROR_CLASSES}


def admin_error_map() -> dict[str, type[OpsError]]:
    """返回管理面错误码到异常类的映射。"""

    logger.info("生成管理面错误码映射，意图=供测试和 API 层校验管理错误覆盖")
    return {error.default_definition.error_code: error for error in ADMIN_ERROR_CLASSES}


def main() -> None:
    """演示错误码映射。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行异常模块示例，意图=打印 P2 覆盖的错误码集合")
    print(sorted(contract_error_map()))
    print(sorted(admin_error_map()))


if __name__ == "__main__":
    main()
