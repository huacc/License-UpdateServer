"""P9 后端 API 交付门静态与集成约束测试。"""

from __future__ import annotations

import re
from pathlib import Path

from app.main import app


TEST_ROOT = Path(__file__).resolve().parent.parent
BACKEND_ROOT = TEST_ROOT.parent
APP_ROOT = BACKEND_ROOT / "app"


def python_source_files() -> list[Path]:
    """返回后端应用和测试目录下的 Python 源文件。"""

    return sorted([*APP_ROOT.rglob("*.py"), *TEST_ROOT.rglob("*.py")])


def test_p9_no_hardcoded_windows_drive_paths_in_python_sources() -> None:
    """验证 Python 源文件不包含硬编码 Windows 盘符路径。"""

    drive_pattern = re.compile(r"[A-Za-z]:\\\\")
    offenders: list[str] = []
    for source_file in python_source_files():
        text = source_file.read_text(encoding="utf-8")
        if drive_pattern.search(text):
            offenders.append(source_file.relative_to(BACKEND_ROOT).as_posix())

    assert offenders == []


def test_p9_private_key_loading_is_limited_to_security_module() -> None:
    """验证私钥加载和 Ed25519 私钥对象只出现在安全模块内。"""

    security_root = APP_ROOT / "modules" / "security"
    private_key_markers = (
        "Ed25519PrivateKey",
        "load_pem_private_key",
        "private_bytes(",
    )
    offenders: list[str] = []
    for source_file in APP_ROOT.rglob("*.py"):
        if source_file.is_relative_to(security_root):
            continue
        text = source_file.read_text(encoding="utf-8")
        if any(marker in text for marker in private_key_markers):
            offenders.append(source_file.relative_to(BACKEND_ROOT).as_posix())

    assert offenders == []


def test_p9_openapi_contains_public_and_admin_tags() -> None:
    """验证 OpenAPI 文档可生成且包含 P9 双 API 面路径。"""

    schema = app.openapi()
    paths = schema["paths"]
    contract_paths = [path for path in paths if path.startswith("/api/contract/v1")]
    admin_paths = [path for path in paths if path.startswith("/admin/api/v1")]

    assert len(contract_paths) >= 6
    assert len(admin_paths) >= 7
    assert "/api/contract/v1/licenses/activations" in paths
    assert "/admin/api/v1/licenses/offline-issue" in paths
    assert "/admin/api/v1/versions/{version_id}/package" in paths


def main() -> None:
    """演示 P9 静态检查扫描根目录。"""

    print(BACKEND_ROOT)


if __name__ == "__main__":
    main()
