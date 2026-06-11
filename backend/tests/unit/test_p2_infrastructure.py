"""P2 核心基础设施层验收测试。"""

from __future__ import annotations

import io
import json

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.api.admin_v1.schemas import AdminHealthData, AdminHealthResponse, HealthCheckItem
from app.api.contract_v1.schemas import ContractHealthResponse
from app.api.middleware import register_middlewares
from app.api.middleware.access_log import AccessLogMiddleware
from app.api.middleware.error_handler import ErrorHandlerMiddleware
from app.api.middleware.request_context import RequestContextMiddleware
from app.core.exceptions import (
    ActivationCodeInvalidError,
    AdminAuthenticationError,
    CONTRACT_ERROR_CLASSES,
    ResourceNotFoundError,
    contract_error_map,
)
from app.main import app
from app.modules.observability.logging import bind_request_id, clear_request_context, configure_logging, get_logger


def test_structlog_outputs_json_and_masks_credentials() -> None:
    """验证 structlog JSON 输出、request_id 上下文和凭据脱敏。"""

    stream = io.StringIO()
    configure_logging(stream=stream)
    bind_request_id("req_p2_logging")
    log = get_logger("tests.p2.logging")
    log.info(
        "p2_logging_check",
        instance_token="inst_token_plain_123456",
        download_token="down_token_plain_abcdef",
        activation_code="activation_plain_654321",
        password="PlainPasswordShouldNotAppear",
    )
    clear_request_context()

    lines = [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]
    event = next(item for item in lines if item.get("event") == "p2_logging_check")
    serialized = json.dumps(event, ensure_ascii=False)

    assert event["level"] == "info"
    assert "timestamp" in event
    assert event["request_id"] == "req_p2_logging"
    assert event["instance_token"] == "****3456"
    assert event["download_token"] == "****cdef"
    assert event["activation_code"] == "****4321"
    assert event["password"] == "****pear"
    assert "inst_token_plain_123456" not in serialized
    assert "PlainPasswordShouldNotAppear" not in serialized


def test_ops_error_map_covers_p2_contract_error_subset() -> None:
    """验证 OpsError 覆盖 P2 指定的对客错误码集合。"""

    expected_codes = {
        "LIC-1001",
        "LIC-1002",
        "LIC-1003",
        "LIC-1007",
        "LIC-1008",
        "UPG-2002",
        "UPG-2003",
        "UPG-2007",
        "SVC-3003",
        "SVC-3004",
    }
    mapping = contract_error_map()

    assert set(mapping) == expected_codes
    for error_class in CONTRACT_ERROR_CLASSES:
        error = error_class()
        assert error.error_code in expected_codes
        assert error.http_status >= 400
        assert error.to_contract_body()["error_code"] == error.error_code


@pytest.mark.asyncio
async def test_error_middleware_separates_contract_and_admin_error_bodies() -> None:
    """验证错误处理中间件按 API 面输出不同错误格式。"""

    test_app = FastAPI()

    @test_app.get("/api/contract/v1/p2-error")
    async def contract_error() -> None:
        """触发对客错误。"""

        raise ActivationCodeInvalidError()

    @test_app.get("/admin/api/v1/p2-error")
    async def admin_error() -> None:
        """触发管理面错误。"""

        raise ResourceNotFoundError()

    register_middlewares(test_app)

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://testserver") as client:
        contract_response = await client.get("/api/contract/v1/p2-error", headers={"X-Request-ID": "req_contract_p2"})
        admin_response = await client.get("/admin/api/v1/p2-error", headers={"X-Request-ID": "req_admin_p2"})

    assert contract_response.status_code == 400
    assert contract_response.headers["X-Request-ID"] == "req_contract_p2"
    assert contract_response.json() == {
        "contract_version": "v1",
        "error_code": "LIC-1001",
        "message": "授权码无效",
        "suggested_action": "请确认授权码是否正确、未使用且与目标实例匹配",
    }
    assert "success" not in contract_response.json()

    assert admin_response.status_code == 404
    assert admin_response.headers["X-Request-ID"] == "req_admin_p2"
    assert admin_response.json()["success"] is False
    assert admin_response.json()["errorCode"] == "OPS-0404"
    assert admin_response.json()["requestId"] == "req_admin_p2"
    assert "contract_version" not in admin_response.json()


def test_main_app_has_three_p2_middlewares_mounted() -> None:
    """验证 main.py 已挂载 P2 三个中间件。"""

    middleware_classes = {middleware.cls for middleware in app.user_middleware}
    assert RequestContextMiddleware in middleware_classes
    assert ErrorHandlerMiddleware in middleware_classes
    assert AccessLogMiddleware in middleware_classes


def test_contract_and_admin_dto_naming_rules() -> None:
    """验证对客 snake_case 与管理面 camelCase DTO 规则。"""

    contract = ContractHealthResponse(status="ok", server_time="2026-06-11T00:00:00Z")
    assert contract.model_dump() == {
        "contract_version": "v1",
        "status": "ok",
        "server_time": "2026-06-11T00:00:00Z",
    }
    with pytest.raises(ValidationError):
        ContractHealthResponse.model_validate({"status": "ok", "serverTime": "2026-06-11T00:00:00Z"})

    admin = AdminHealthResponse(
        data=AdminHealthData(
            status="ok",
            environment="local",
            server_time="2026-06-11T00:00:00Z",
            checks=[HealthCheckItem(name="database", status="ok", detail="connected")],
        ),
        request_id="req_admin_schema",
    )
    dumped = admin.model_dump(by_alias=True)
    assert dumped["requestId"] == "req_admin_schema"
    assert dumped["data"]["serverTime"] == "2026-06-11T00:00:00Z"
    assert dumped["data"]["checks"][0]["name"] == "database"


def test_admin_error_body_uses_ui_error_shape() -> None:
    """验证管理面异常体使用 UI 约定的 camelCase 错误字段。"""

    error = AdminAuthenticationError()
    body = error.to_admin_body("req_admin_error")
    assert body == {
        "success": False,
        "errorCode": "OPS-0401",
        "errorMessage": "管理员认证失败",
        "requestId": "req_admin_error",
    }


def main() -> None:
    """演示 P2 单元测试文件名称。"""

    print(__file__)


if __name__ == "__main__":
    main()
