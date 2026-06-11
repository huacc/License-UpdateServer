"""Ed25519 密钥加载与管理模块。

本模块落实 P3.2：
- 这是应用内唯一读取 OPS 私钥文件的位置。
- 私钥对象只保存在 `KeyStore` 内部，不通过属性、响应或日志外泄。
- 提供 key_id 管理和公钥导出，支持后续密钥轮换。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.core.exceptions import SystemInternalError
from app.settings import Settings, settings


logger = logging.getLogger(__name__)


def resolve_key_path(private_key_path: str | Path, settings_obj: Settings = settings) -> Path:
    """解析私钥文件路径。

    相对路径统一交给全局配置解析到后端根目录；绝对路径仅用于测试夹具和部署挂载后传入的
    已解析路径，代码中不写死任何本机盘符。
    """

    logger.info("解析私钥路径，意图=统一私钥文件定位且避免硬编码本机路径")
    path = Path(private_key_path)
    if path.is_absolute():
        return path
    return settings_obj.resolve_backend_path(path.as_posix())


def load_ed25519_private_key(private_key_path: str | Path) -> Ed25519PrivateKey:
    """从 PEM 文件加载 Ed25519 私钥。

    核心护栏：
    - 只记录文件名，不记录私钥内容。
    - 缺失、格式错误或非 Ed25519 时统一抛出系统内部错误。
    """

    path = Path(private_key_path)
    logger.info("加载 Ed25519 私钥，意图=为签名服务提供密钥句柄", extra={"key_file": path.name})
    try:
        private_key_bytes = path.read_bytes()
    except FileNotFoundError as exc:
        logger.error("私钥文件不存在，意图=阻止无密钥状态下继续签名", extra={"key_file": path.name})
        raise SystemInternalError(message="OPS 私钥文件不存在") from exc
    except OSError as exc:
        logger.error("私钥文件读取失败，意图=阻止不完整密钥参与签名", extra={"key_file": path.name})
        raise SystemInternalError(message="OPS 私钥文件读取失败") from exc

    try:
        loaded_key = serialization.load_pem_private_key(private_key_bytes, password=None)
    except ValueError as exc:
        logger.error("私钥 PEM 格式无效，意图=阻止错误密钥参与签名", extra={"key_file": path.name})
        raise SystemInternalError(message="OPS 私钥 PEM 格式无效") from exc

    if not isinstance(loaded_key, Ed25519PrivateKey):
        logger.error("私钥算法不是 Ed25519，意图=强制遵守 contract_v1 签名算法")
        raise SystemInternalError(message="OPS 私钥不是 Ed25519")
    return loaded_key


class KeyStore:
    """私钥与公钥持有者。

    私钥永不出本类；对外只提供签名方法和公钥导出方法。
    """

    def __init__(
        self,
        private_key_path: str | Path,
        key_id: str,
        *,
        additional_private_key_paths: Mapping[str, str | Path] | None = None,
        settings_obj: Settings = settings,
    ) -> None:
        """初始化密钥存储。"""

        logger.info("初始化 KeyStore，意图=加载 active key 并准备密钥轮换索引", extra={"key_id": key_id})
        if not key_id:
            raise SystemInternalError(message="OPS_KEY_ID 不能为空")

        self._active_key_id = key_id
        self._private_keys: dict[str, Ed25519PrivateKey] = {}
        active_path = resolve_key_path(private_key_path, settings_obj)
        self._private_keys[key_id] = load_ed25519_private_key(active_path)

        for extra_key_id, extra_path in (additional_private_key_paths or {}).items():
            if not extra_key_id:
                raise SystemInternalError(message="轮换 key_id 不能为空")
            resolved_extra_path = resolve_key_path(extra_path, settings_obj)
            self._private_keys[extra_key_id] = load_ed25519_private_key(resolved_extra_path)

    @classmethod
    def from_settings(cls, settings_obj: Settings = settings) -> "KeyStore":
        """从全局配置创建 KeyStore。"""

        logger.info("从配置创建 KeyStore，意图=统一使用 OPS_PRIVATE_KEY_PATH 与 OPS_KEY_ID")
        return cls(
            private_key_path=settings_obj.ops_private_key_file,
            key_id=settings_obj.ops_key_id,
            settings_obj=settings_obj,
        )

    @property
    def key_id(self) -> str:
        """返回当前 active key_id。"""

        logger.info("读取 active key_id，意图=写入签名对象供验签方选公钥")
        return self._active_key_id

    def list_key_ids(self) -> list[str]:
        """列出当前 KeyStore 持有的 key_id。"""

        logger.info("列出 key_id，意图=支持后续密钥轮换状态检查")
        return sorted(self._private_keys)

    def _get_private_key(self, key_id: str | None = None) -> Ed25519PrivateKey:
        """读取内部私钥句柄。

        该方法仅供本类内部使用，禁止外部直接取得私钥对象。
        """

        selected_key_id = key_id or self._active_key_id
        try:
            return self._private_keys[selected_key_id]
        except KeyError as exc:
            logger.error("key_id 未命中，意图=阻止使用未知密钥签名", extra={"key_id": selected_key_id})
            raise SystemInternalError(message="OPS key_id 未加载") from exc

    def sign(self, message: bytes, *, key_id: str | None = None) -> bytes:
        """使用指定 key_id 对消息签名，返回原始签名字节。"""

        selected_key_id = key_id or self._active_key_id
        logger.info("执行 Ed25519 签名，意图=为规范化 JSON 字节生成签名", extra={"key_id": selected_key_id})
        return self._get_private_key(selected_key_id).sign(message)

    def public_key_pem(self, *, key_id: str | None = None) -> str:
        """导出 PEM 公钥文本，不包含私钥。"""

        selected_key_id = key_id or self._active_key_id
        logger.info("导出 Ed25519 公钥，意图=供客户侧验签或测试闭环使用", extra={"key_id": selected_key_id})
        public_key = self._get_private_key(selected_key_id).public_key()
        return public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")


def main() -> None:  # pragma: no cover
    """演示 KeyStore 配置入口。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行 KeyStore 示例，意图=展示默认 key_id 配置")
    print(settings.ops_key_id)


if __name__ == "__main__":  # pragma: no cover
    main()
