"""管理面 DTO 基类与统一响应模型。

管理面服务厂商内部 UI：
- Python 代码内部使用 snake_case。
- JSON 出入参通过 alias_generator 转为 camelCase。
- 成功响应使用 `{ success, data, message, requestId }` 包络。
- 错误响应使用 `{ success:false, errorCode, errorMessage, requestId }`。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


logger = logging.getLogger(__name__)
DataT = TypeVar("DataT")


class AdminSchema(BaseModel):
    """管理面 DTO 基类。"""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class AdminResponse(AdminSchema, Generic[DataT]):
    """管理面统一成功响应。"""

    success: bool = True
    data: DataT | None = None
    message: str = ""
    request_id: str = Field(serialization_alias="requestId")


class AdminError(AdminSchema):
    """管理面统一错误响应。"""

    success: bool = False
    error_code: str = Field(serialization_alias="errorCode")
    error_message: str = Field(serialization_alias="errorMessage")
    request_id: str = Field(serialization_alias="requestId")


class AdminPage(AdminSchema):
    """管理面分页数据结构。"""

    items: list[Any]
    total: int
    page: int
    page_size: int = Field(serialization_alias="pageSize")


class HealthCheckItem(AdminSchema):
    """管理面健康检查单项结果。"""

    name: str
    status: str
    detail: str


class AdminHealthData(AdminSchema):
    """管理面健康检查数据。"""

    status: str
    environment: str
    server_time: str
    checks: list[HealthCheckItem]


AdminHealthResponse = AdminResponse[AdminHealthData]


class LoginRequest(AdminSchema):
    """管理员登录请求。"""

    username: str
    password: str


class ChangePasswordRequest(AdminSchema):
    """管理员修改密码请求。"""

    old_password: str
    new_password: str


class CustomerCreateRequest(AdminSchema):
    """创建客户请求。"""

    name: str
    customer_type: str = "end_customer"
    parent_customer_id: str | None = None
    contact: str | None = None
    note: str | None = None


class CustomerUpdateRequest(AdminSchema):
    """编辑客户请求。"""

    name: str | None = None
    customer_type: str | None = None
    parent_customer_id: str | None = None
    contact: str | None = None
    note: str | None = None


class ProductCreateRequest(AdminSchema):
    """创建产品请求。"""

    code: str
    name: str
    description: str | None = None


class ProductUpdateRequest(AdminSchema):
    """编辑产品请求。"""

    code: str | None = None
    name: str | None = None
    description: str | None = None


class InstanceCreateRequest(AdminSchema):
    """创建实例请求。"""

    customer_id: str
    product_id: str | None = None
    name: str
    environment: str | None = None
    contact: str | None = None
    note: str | None = None


class InstanceUpdateRequest(AdminSchema):
    """编辑实例请求。"""

    name: str | None = None
    product_id: str | None = None
    environment: str | None = None
    contact: str | None = None
    note: str | None = None


class LicenseIssueRequest(AdminSchema):
    """在线签发 License 请求。"""

    customer_id: str
    product_id: str | None = None
    instance_id: str
    edition: str
    expires_at: datetime
    max_users: int
    features: list[str]
    machine_fingerprint_hash: str | None = None
    fingerprint_schema_version: str = "1"
    factor_hashes: dict[str, str] | None = None
    lease_required: bool = True
    lease_interval_hours: int | None = 168
    grace_period_hours: int = 336
    degradation_policy: dict[str, Any] | None = None


class MachineCodeParseRequest(AdminSchema):
    """机器码解析请求。"""

    machine_code: dict[str, Any] | str


class OfflineIssueRequest(AdminSchema):
    """离线签发请求。"""

    machine_code: dict[str, Any] | str
    edition: str
    expires_at: datetime
    max_users: int
    features: list[str]
    grace_period_hours: int = 336
    degradation_policy: dict[str, Any] | None = None


class RevokeLicenseRequest(AdminSchema):
    """吊销 License 请求。"""

    reason: str


class VersionCreateRequest(AdminSchema):
    """创建版本请求。"""

    product_id: str | None = None
    version: str
    platform: str
    min_upgradable_version: str
    max_upgradable_version: str
    channel: str = "stable"
    release_notes: str | None = None
    requires_feature: str | None = None
    rollback_allowed: bool = False
    db_migration: dict[str, Any] = Field(default_factory=lambda: {"migrates": False})


def main() -> None:
    """演示管理面健康响应模型。"""

    logging.basicConfig(level=logging.INFO)
    response = AdminHealthResponse(
        data=AdminHealthData(
            status="ok",
            environment="local",
            server_time="2026-06-11T00:00:00Z",
            checks=[HealthCheckItem(name="database", status="ok", detail="connected")],
        ),
        request_id="req_demo",
    )
    logger.info("运行管理面 DTO 示例，意图=展示 camelCase 输出")
    print(response.model_dump(by_alias=True))


if __name__ == "__main__":
    main()
