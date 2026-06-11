"""升级包 checksum 与包内结构检测。

本模块落实 P8.2 / P8.4：
- 文件 checksum 按块读取，避免大文件进内存。
- 目录 checksum 按相对路径排序后计算，确保 `migrations/` 下脚本也进入摘要。
- 支持 zip/tar 包的 `migrations/` 目录检测，用于 OPS 侧阻止声明迁移但缺少脚本目录的发布。
"""

from __future__ import annotations

import hashlib
import logging
import tarfile
import zipfile
from pathlib import Path


logger = logging.getLogger(__name__)
CHUNK_SIZE = 1024 * 1024


def _update_file_hash(hasher: "hashlib._Hash", file_path: Path) -> None:
    """按块把文件内容写入哈希器。"""

    logger.info("按块读取文件计算摘要，意图=避免升级包整体进入内存", extra={"file_name": file_path.name})
    with file_path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            hasher.update(chunk)


def sha256_path(path: Path) -> str:
    """计算文件或目录的 SHA-256 摘要。"""

    logger.info("计算升级包 SHA-256，意图=生成 manifest checksum_sha256")
    resolved_path = path.resolve()
    hasher = hashlib.sha256()
    if resolved_path.is_file():
        _update_file_hash(hasher, resolved_path)
        return hasher.hexdigest()
    if resolved_path.is_dir():
        for file_path in sorted(item for item in resolved_path.rglob("*") if item.is_file()):
            relative_name = file_path.relative_to(resolved_path).as_posix()
            hasher.update(relative_name.encode("utf-8"))
            _update_file_hash(hasher, file_path)
        return hasher.hexdigest()
    raise FileNotFoundError(f"升级包路径不存在: {path}")


def package_contains_migrations(path: Path) -> bool:
    """检测升级包是否包含 `migrations/` 目录。"""

    logger.info("检测升级包 migrations 目录，意图=声明迁移时阻止缺少脚本目录的发布")
    resolved_path = path.resolve()
    if resolved_path.is_dir():
        return (resolved_path / "migrations").is_dir()
    if zipfile.is_zipfile(resolved_path):
        with zipfile.ZipFile(resolved_path) as archive:
            return any(name.startswith("migrations/") and name != "migrations/" for name in archive.namelist())
    if tarfile.is_tarfile(resolved_path):
        with tarfile.open(resolved_path) as archive:
            return any(member.name.startswith("migrations/") and member.isfile() for member in archive.getmembers())
    return False


def main() -> None:
    """演示 checksum 模块常量。"""

    logging.basicConfig(level=logging.INFO)
    print(CHUNK_SIZE)


if __name__ == "__main__":
    main()
