"""升级包本地文件系统存储。

本模块落实 P8.2 / 后端详设 §8.3：
- 升级包保存在配置项 `STORAGE_PACKAGES_DIR` 指向的相对目录下。
- 文件源按块复制，避免上传包整体进入内存。
- 数据库只保存相对后端根目录的路径，便于跨机器部署和 GitHub 安全提交。
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import BinaryIO

from app.settings import Settings, settings


logger = logging.getLogger(__name__)
CHUNK_SIZE = 1024 * 1024


class PackageStorage:
    """升级包本地存储适配器。"""

    def __init__(self, settings_obj: Settings = settings) -> None:
        """初始化包存储适配器。"""

        logger.info("初始化升级包存储，意图=绑定配置中的相对存储目录")
        self.settings = settings_obj
        self.root_path = settings_obj.storage_packages_path

    def save_stream(self, *, package_id: str, file_name: str, source: Path | BinaryIO) -> str:
        """保存上传包并返回相对后端根目录路径。"""

        logger.info("保存升级包，意图=按块落盘并只返回相对路径", extra={"package_id": package_id})
        destination_dir = self.root_path / package_id
        destination_dir.mkdir(parents=True, exist_ok=True)
        source_path = source if isinstance(source, Path) else None
        if source_path is not None and source_path.is_dir():
            destination = destination_dir / file_name
            if destination.exists():
                shutil.rmtree(destination)
            shutil.copytree(source_path, destination)
            return destination.relative_to(self.settings.backend_root).as_posix()

        destination = destination_dir / file_name
        with destination.open("wb") as target:
            if source_path is not None:
                with source_path.open("rb") as handle:
                    self._copy_stream(handle, target)
            else:
                self._copy_stream(source, target)
        return destination.relative_to(self.settings.backend_root).as_posix()

    @staticmethod
    def _copy_stream(source: BinaryIO, target: BinaryIO) -> None:
        """按固定块大小复制二进制流。"""

        logger.info("按块复制升级包流，意图=避免大文件上传占满内存")
        while chunk := source.read(CHUNK_SIZE):
            target.write(chunk)

    def resolve_package_path(self, relative_path: str) -> Path:
        """把数据库中的相对包路径解析为真实路径。"""

        logger.info("解析升级包相对路径，意图=供 checksum 与下载流式读取使用")
        return self.settings.resolve_backend_path(relative_path)


def main() -> None:
    """演示包存储默认根目录。"""

    logging.basicConfig(level=logging.INFO)
    print(PackageStorage().root_path)


if __name__ == "__main__":
    main()
