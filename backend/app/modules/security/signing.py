"""Ed25519 签名服务。

本模块落实 P3.3：
- 全系统 License 与 manifest 的唯一签名出口。
- 只通过 `KeyStore.sign()` 使用私钥，不直接接触私钥对象。
- 签名输入固定为契约 §2.3 的 canonical JSON 字节。
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Mapping
from typing import Any

from app.core.exceptions import SystemInternalError
from app.modules.security.canonical import canonicalize
from app.modules.security.keystore import KeyStore
from app.settings import Settings, settings


logger = logging.getLogger(__name__)
SIGNATURE_ALGORITHM = "Ed25519"
DEV_HMAC_ENVIRONMENTS = {"local", "dev", "development", "test", "testing"}


def base64url_encode_without_padding(value: bytes) -> str:
    """把原始字节编码为 Base64URL 无填充文本。"""

    logger.info("执行 Base64URL 编码，意图=生成契约要求的无填充签名文本")
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def base64url_decode_without_padding(value: str) -> bytes:
    """把 Base64URL 无填充文本解码为原始字节。"""

    logger.info("执行 Base64URL 解码，意图=还原签名字节用于验签")
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode((value + padding).encode("ascii"))


def validate_dev_hmac_policy(settings_obj: Settings = settings) -> None:
    """校验 DEV_ALLOW_HMAC 只能在开发/测试环境开启。

    当前 P3 不实现 HMAC 签名，只提供交付护栏：一旦生产环境打开 dev 降级开关即启动失败。
    """

    logger.info("校验 HMAC 开发降级开关，意图=阻止生产环境启用对称签名降级")
    if settings_obj.dev_allow_hmac and settings_obj.environment.lower() not in DEV_HMAC_ENVIRONMENTS:
        raise SystemInternalError(message="DEV_ALLOW_HMAC 只能在开发或测试环境启用")


class SigningService:
    """License 与 manifest 的唯一签名服务。"""

    def __init__(self, keystore: KeyStore, *, settings_obj: Settings = settings) -> None:
        """初始化签名服务。"""

        logger.info("初始化签名服务，意图=绑定 KeyStore 并检查签名安全开关")
        validate_dev_hmac_policy(settings_obj)
        self._keystore = keystore

    def sign_object(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """签名任意契约对象并回填签名字段。"""

        logger.info("签名契约对象，意图=按 canonical JSON 生成 Ed25519 签名")
        signed_payload = dict(payload)
        signed_payload["signature_algorithm"] = SIGNATURE_ALGORITHM
        signed_payload["key_id"] = self._keystore.key_id
        message = canonicalize(signed_payload)
        signature = self._keystore.sign(message)
        signed_payload["signature"] = base64url_encode_without_padding(signature)
        return signed_payload

    def sign_license(self, license_dict: Mapping[str, Any]) -> dict[str, Any]:
        """签名 License 对象。"""

        logger.info("签名 License，意图=产出客户侧可验签的 License JSON")
        return self.sign_object(license_dict)

    def sign_manifest(self, manifest_dict: Mapping[str, Any]) -> dict[str, Any]:
        """签名升级包 manifest 对象。"""

        logger.info("签名 manifest，意图=产出客户侧可验签的升级包清单")
        return self.sign_object(manifest_dict)


def create_signing_service(settings_obj: Settings = settings) -> SigningService:
    """从全局配置创建签名服务。"""

    logger.info("从配置创建签名服务，意图=统一使用配置中的 KeyStore")
    return SigningService(KeyStore.from_settings(settings_obj), settings_obj=settings_obj)


def main() -> None:  # pragma: no cover
    """演示签名服务常量。"""

    logging.basicConfig(level=logging.INFO)
    logger.info("运行签名服务示例，意图=展示签名算法名称")
    print(SIGNATURE_ALGORITHM)


if __name__ == "__main__":  # pragma: no cover
    main()
