"""对客面 DTO 基类与基础响应模型。

对客面必须严格遵守 `contract/v1`：
- 字段保持 snake_case。
- 不套管理面的统一包络。
- 禁止响应或请求出现契约外字段。
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator


logger = logging.getLogger(__name__)
SNAKE_CASE_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class ContractSchema(BaseModel):
    """对客面 DTO 基类。"""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def reject_non_snake_case_keys(cls, data: Any) -> Any:
        """拒绝非 snake_case 的输入字段。"""

        logger.info("校验对客 DTO 字段命名，意图=确保 contract_v1 字段不被 camelCase 污染")
        if isinstance(data, dict):
            invalid_keys = [key for key in data if isinstance(key, str) and not SNAKE_CASE_PATTERN.fullmatch(key)]
            if invalid_keys:
                raise ValueError(f"对客 DTO 仅允许 snake_case 字段: {invalid_keys}")
        return data


class ContractErrorResponse(ContractSchema):
    """契约 §8 错误响应体。"""

    contract_version: str = "v1"
    error_code: str
    message: str
    suggested_action: str


class ContractHealthResponse(ContractSchema):
    """对客轻量健康检查响应。"""

    contract_version: str = "v1"
    status: str
    server_time: str


class ActivationRequest(ContractSchema):
    """在线激活请求。"""

    contract_version: str = "v1"
    activation_code: str
    instance_id: str
    machine_fingerprint_hash: str
    fingerprint_schema_version: str = "1"
    factor_hashes: dict[str, str] | None = None
    platform: str
    app_version: str | None = None
    nonce: str
    request_time: datetime | str


class LeaseRenewRequest(ContractSchema):
    """在线续租请求。"""

    contract_version: str = "v1"
    instance_id: str
    license_id: str
    machine_fingerprint_hash: str
    nonce: str
    request_time: datetime | str
    current_lease_id: str | None = None
    app_version: str | None = None
    rotate_token: bool = False


class UpdateCheckRequest(ContractSchema):
    """检查更新请求。"""

    contract_version: str = "v1"
    instance_id: str
    current_version: str
    platform: str
    license_status_digest: str
    channel: str = "stable"


class DownloadGrantRequest(ContractSchema):
    """下载授权请求。"""

    contract_version: str = "v1"
    instance_id: str
    version: str
    license_status_digest: str
    nonce: str
    request_time: datetime | str
    platform: str | None = None


class ContractResponse(ContractSchema):
    """对客通用响应。"""

    contract_version: str = "v1"



def main() -> None:
    """演示对客健康响应模型。"""

    logging.basicConfig(level=logging.INFO)
    response = ContractHealthResponse(status="ok", server_time="2026-06-11T00:00:00Z")
    print(response.model_dump())


if __name__ == "__main__":
    main()
