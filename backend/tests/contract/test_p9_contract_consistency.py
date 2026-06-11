"""P9 contract_v1 与 admin_v1 API 契约一致性验收测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


TEST_ROOT = Path(__file__).resolve().parent.parent


def utc_now_text() -> str:
    """生成契约请求需要的 UTC 时间文本。"""

    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def mounted_paths() -> set[tuple[str, str]]:
    """读取 FastAPI 当前挂载的路径与方法集合。"""

    paths: set[tuple[str, str]] = set()
    for route in app.routes:
        methods = getattr(route, "methods", None)
        path = getattr(route, "path", None)
        if path is None or methods is None:
            continue
        for method in methods:
            if method in {"HEAD", "OPTIONS"}:
                continue
            paths.add((method, path))
    return paths


def test_p9_route_inventory_covers_contract_and_admin_groups() -> None:
    """验证 P9 要求的 6 个对客端点和 7 组管理面 API 已挂载。"""

    paths = mounted_paths()
    expected_contract_routes = {
        ("POST", "/api/contract/v1/licenses/activations"),
        ("POST", "/api/contract/v1/licenses/leases"),
        ("POST", "/api/contract/v1/updates/check"),
        ("POST", "/api/contract/v1/updates/download-grant"),
        ("GET", "/api/contract/v1/updates/download"),
        ("GET", "/api/contract/v1/health"),
    }
    admin_groups = {
        "auth",
        "customers",
        "instances",
        "licenses",
        "versions",
        "audits",
        "health",
    }
    mounted_admin_paths = {path for _, path in paths if path.startswith("/admin/api/v1")}

    missing_contract_routes = expected_contract_routes - paths
    missing_admin_groups = [
        group
        for group in admin_groups
        if not any(path == f"/admin/api/v1/{group}" or path.startswith(f"/admin/api/v1/{group}/") for path in mounted_admin_paths)
    ]

    assert missing_contract_routes == set()
    assert missing_admin_groups == []


@pytest.mark.asyncio
async def test_p9_contract_health_and_bearer_error_shape() -> None:
    """验证对客健康检查免认证，Bearer 缺失时按契约错误码返回。"""

    suffix = uuid4().hex[:12]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        health_response = await client.get("/api/contract/v1/health", headers={"X-Request-ID": f"req_p9_health_{suffix}"})
        check_response = await client.post(
            "/api/contract/v1/updates/check",
            json={
                "contract_version": "v1",
                "instance_id": f"inst_p9_missing_bearer_{suffix}",
                "current_version": "v1.0.0",
                "platform": "windows",
                "license_status_digest": "valid",
            },
            headers={"X-Request-ID": f"req_p9_no_bearer_{suffix}"},
        )

    assert health_response.status_code == 200
    assert set(health_response.json()) == {"contract_version", "status", "server_time"}
    assert health_response.json()["contract_version"] == "v1"
    assert health_response.json()["status"] == "ok"

    error_body = check_response.json()
    assert check_response.status_code == 401
    assert set(error_body) == {"contract_version", "error_code", "message", "suggested_action"}
    assert error_body["contract_version"] == "v1"
    assert error_body["error_code"] == "LIC-1008"
    assert error_body["message"]
    assert error_body["suggested_action"] == "请重新激活实例或联系厂商管理员重置凭据"


@pytest.mark.asyncio
async def test_p9_admin_health_without_auth_and_camel_case_shape() -> None:
    """验证管理面健康检查为免登录端点且响应保持 camelCase 包络。"""

    suffix = uuid4().hex[:12]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        response = await client.get("/admin/api/v1/health", headers={"X-Request-ID": f"req_p9_admin_health_{suffix}"})

    body = response.json()
    assert response.status_code == 200
    assert body["success"] is True
    assert body["requestId"] == f"req_p9_admin_health_{suffix}"
    assert "serverTime" in body["data"]
    assert "server_time" not in body["data"]
    assert {item["name"] for item in body["data"]["checks"]} >= {"database", "storage", "keystore", "recentFailures"}


def main() -> None:
    """演示 P9 契约测试根目录。"""

    print(TEST_ROOT)


if __name__ == "__main__":
    main()
